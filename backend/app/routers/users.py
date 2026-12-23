from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from sqlalchemy import func as sa_func, nulls_last
from typing import List, Optional
from datetime import datetime, timezone

from ..database import get_db
from .. import models, schemas, skill, auth as auth_utils
from ..models import GAME_FACTIONS, GAME_ELO_ATTR
from ..audit import log_action, log_field_changes

router = APIRouter(prefix="/api/users", tags=["users"])

_ELO_SORT_COL = {
    "his": models.User.elo_rating,
    "vq":  models.User.elo_rating_vq,
    "tm":  models.User.elo_rating_tm,
}


@router.get("/", response_model=List[schemas.UserSummary])
def list_users(
    include_inactive: bool = False,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth_utils.get_current_user),
):
    q = db.query(models.User)
    if include_inactive:
        if current_user.role != models.UserRole.admin:
            raise HTTPException(status_code=403, detail="Admin only")
    else:
        q = q.filter(models.User.is_active == True)
    users = q.order_by(models.User.elo_rating.desc()).all()

    tourn_counts = dict(
        db.query(models.TournamentPlayer.user_id, sa_func.count(models.TournamentPlayer.id))
        .group_by(models.TournamentPlayer.user_id)
        .all()
    )
    result = []
    for u in users:
        row = schemas.UserSummary.model_validate(u)
        row.tournaments_count = tourn_counts.get(u.id, 0)
        result.append(row)
    skills = skill.by_user_all(db)
    for row in result:
        row.skills = skills.get(row.id, {})
    # Strongest first, by the HIS OpenSkill (the unrated, at 0, after the rated)
    result.sort(key=lambda r: -r.skills.get("his", 0.0))
    return result


@router.get("/community")
def community_players(db: Session = Depends(get_db)):
    """Public: players who have appeared in at least one game (any status, any game type)."""
    player_ids = db.query(models.GamePlayer.user_id).distinct().subquery()
    users = (
        db.query(models.User)
        .filter(models.User.id.in_(player_ids), models.User.is_active == True)
        .order_by(nulls_last(models.User.country), models.User.last_name)
        .all()
    )
    return [
        {"id": u.id, "name": f"{u.first_name} {u.last_name}".strip(), "country": u.country}
        for u in users
    ]


@router.get("/map")
def players_map(
    db: Session = Depends(get_db),
    viewer: models.User = Depends(auth_utils.get_current_user),
):
    """Members only: every active member whose city has coordinates, grouped by
    city. A player is always placed at the centre of their city, never anywhere
    more precise (the city is asked in the members-only part of registration)."""
    rows = (
        db.query(models.User.id, models.User.first_name, models.User.last_name, models.City)
        .join(models.City, models.City.id == models.User.city_id)
        .filter(models.User.is_active == True,  # noqa: E712
                models.City.lat.isnot(None), models.City.lon.isnot(None))
        .all()
    )
    cities: dict = {}
    for uid, first, last, city in rows:
        c = cities.setdefault(city.id, {
            "id": city.id, "name": city.name, "region": city.region, "country": city.country,
            "lat": round(city.lat, 4), "lon": round(city.lon, 4), "count": 0, "players": [],
        })
        c["count"] += 1
        c["players"].append({"id": uid, "name": f"{first} {last}".strip()})
    out = sorted(cities.values(), key=lambda c: (-c["count"], c["name"]))
    for c in out:
        c["players"].sort(key=lambda p: p["name"].lower())
    return {"cities": out, "total": sum(c["count"] for c in out), "my_city_id": viewer.city_id}


@router.get("/ranking", response_model=List[schemas.UserSummary])
def ranking(
    game: str = Query("his"),
    db: Session = Depends(get_db),
    viewer: Optional[models.User] = Depends(auth_utils.get_optional_user),
):
    sort_col = _ELO_SORT_COL.get(game, models.User.elo_rating)
    played_col = {
        "his": models.User.games_played,
        "vq":  models.User.games_played_vq,
        "tm":  models.User.games_played_tm,
    }.get(game, models.User.games_played)
    users = (
        db.query(models.User)
        .filter(models.User.is_active == True, played_col > 0)
        .order_by(sort_col.desc())
        .all()
    )
    if not users:
        return []
    # Inject last completed game date for the selected game type
    last_game_rows = (
        db.query(
            models.GamePlayer.user_id,
            sa_func.max(sa_func.coalesce(models.Game.completed_at, models.Game.created_at)).label("lg")
        )
        .join(models.Game, models.Game.id == models.GamePlayer.game_id)
        .filter(
            models.Game.status == models.GameStatus.completed,
            models.Game.game_type == (game if game in ("his", "vq", "tm") else "his"),
        )
        .group_by(models.GamePlayer.user_id)
        .all()
    )
    last_game_map = {row.user_id: row.lg for row in last_game_rows}
    for u in users:
        u.last_game_at = last_game_map.get(u.id)
    result = [schemas.UserSummary.model_validate(u) for u in users]
    # Podiums (1st-3rd) in tournaments that have finished, for the medals by each name.
    pod_rows = (
        db.query(models.TournamentPlayer.user_id, models.TournamentPlayer.final_position,
                 models.Tournament.name, models.Tournament.ended_at)
        .join(models.Tournament, models.Tournament.id == models.TournamentPlayer.tournament_id)
        .filter(
            models.Tournament.status == models.TournamentStatus.completed,
            models.TournamentPlayer.final_position.between(1, 3),
            models.TournamentPlayer.disqualified == False,  # noqa: E712
        )
        .order_by(models.TournamentPlayer.final_position, models.Tournament.ended_at)
        .all()
    )
    honours: dict = {}
    for uid, pos, name, _ in pod_rows:
        honours.setdefault(uid, []).append({"position": pos, "name": name})
    for r in result:
        r.honours = honours.get(r.id, [])
    skills = {sr.user_id: sr for sr in db.query(models.SkillRating)
              .filter(models.SkillRating.game_type == game)}
    for r in result:
        sr = skills.get(r.id)
        if sr:
            r.skill, r.skill_mu, r.skill_sigma = skill.shown(sr.mu, sr.sigma), sr.mu, sr.sigma
    # The ranking is the OpenSkill's; the Elo order above only breaks ties.
    result.sort(key=lambda r: -(r.skill if r.skill is not None else 0.0))
    # Contact details (email) are visible only to authenticated viewers.
    if viewer is None:
        for r in result:
            r.email = None
    return result


@router.post("/", response_model=schemas.UserPublic, status_code=201)
def create_user(data: schemas.UserCreate, db: Session = Depends(get_db), admin: models.User = Depends(auth_utils.require_admin)):
    if db.query(models.User).filter(models.User.email == data.email.lower()).first():
        raise HTTPException(status_code=400, detail="Email is already registered")
    user = models.User(
        first_name=data.first_name.strip(), last_name=data.last_name.strip(),
        email=data.email.lower(), phone=data.phone, country=data.country,
        hashed_password=auth_utils.hash_password(data.password), role=data.role,
    )
    db.add(user)
    db.flush()
    log_action(db, admin, f"Created user '{user.display_name}' ({data.role.value})", "user", user.id,
               event="user_created", details={"role": data.role.value, "email": user.email})
    db.commit(); db.refresh(user)
    return user


@router.get("/birthdays", response_model=list[dict])
def upcoming_birthdays(
    limit: int = Query(5, ge=1, le=20),
    db: Session = Depends(get_db),
    _: models.User = Depends(auth_utils.require_moderator_or_admin),
):
    """Return the next N upcoming birthdays among active users."""
    from datetime import date
    today = date.today()

    users = (
        db.query(models.User)
        .filter(models.User.birth_date.isnot(None), models.User.is_active.is_(True))
        .all()
    )

    results = []
    for u in users:
        bd = u.birth_date
        try:
            this_year = bd.replace(year=today.year)
        except ValueError:
            this_year = date(today.year, 3, 1)  # Feb 29 → Mar 1 in non-leap years
        next_bday = this_year if this_year >= today else (
            bd.replace(year=today.year + 1) if bd.month != 2 or bd.day != 29
            else date(today.year + 1, 3, 1)
        )
        results.append({
            "id": u.id,
            "name": u.display_name,
            "birth_date": str(bd),
            "next_birthday": str(next_bday),
            "days_until": (next_bday - today).days,
            "age_turning": next_bday.year - bd.year,
        })

    results.sort(key=lambda x: x["days_until"])
    return results[:limit]


@router.get("/birthdays/today", response_model=list[dict])
def todays_birthdays(db: Session = Depends(get_db)):
    """Public: active users whose birthday is today (in server's local date).
    Used by the home banner; intentionally minimal — id, name, country, age."""
    from datetime import date
    today = date.today()
    users = (
        db.query(models.User)
        .filter(models.User.birth_date.isnot(None), models.User.is_active.is_(True))
        .all()
    )
    out = []
    for u in users:
        bd = u.birth_date
        # Feb 29 birthdays celebrate on Mar 1 in non-leap years.
        match_month, match_day = bd.month, bd.day
        if bd.month == 2 and bd.day == 29:
            try:
                date(today.year, 2, 29)
            except ValueError:
                match_month, match_day = 3, 1
        if match_month == today.month and match_day == today.day:
            out.append({
                "id": u.id,
                "name": u.display_name,
                "country": u.country,
                "age_turning": today.year - bd.year,
            })
    out.sort(key=lambda x: x["name"])
    return out


@router.get("/{user_id}", response_model=schemas.UserPublic)
def get_user(user_id: int, db: Session = Depends(get_db), _: models.User = Depends(auth_utils.get_current_user)):
    user = db.query(models.User).filter(models.User.id == user_id).first()
    if not user: raise HTTPException(status_code=404, detail="User not found")
    return user


@router.put("/{user_id}", response_model=schemas.UserPublic)
def update_user(user_id: int, data: schemas.UserUpdate, db: Session = Depends(get_db), admin: models.User = Depends(auth_utils.require_admin)):
    user = db.query(models.User).filter(models.User.id == user_id).first()
    if not user: raise HTTPException(status_code=404, detail="User not found")
    fields = ("first_name", "last_name", "email", "phone", "country", "birth_date", "bio", "role")
    before = {f: getattr(user, f) for f in fields}
    was_active = user.is_active
    if data.email and data.email.lower() != user.email:
        if db.query(models.User).filter(models.User.email == data.email.lower()).first():
            raise HTTPException(status_code=400, detail="Email is already in use")
        user.email = data.email.lower()
    if data.first_name is not None: user.first_name = data.first_name.strip()
    if data.last_name is not None:  user.last_name = data.last_name.strip()
    if data.phone is not None:      user.phone = data.phone
    if data.country is not None:    user.country = data.country
    if data.role is not None:
        if user.id == admin.id and data.role != models.UserRole.admin:
            raise HTTPException(status_code=400, detail="You cannot remove your own admin role")
        user.role = data.role
    if data.is_active is not None:
        if user.id == admin.id and not data.is_active:
            raise HTTPException(status_code=400, detail="You cannot deactivate your own account")
        user.is_active = data.is_active
    if "birth_date" in data.model_fields_set: user.birth_date = data.birth_date
    if "bio" in data.model_fields_set:        user.bio = (data.bio or "").strip() or None
    if data.password: user.hashed_password = auth_utils.hash_password(data.password)
    log_field_changes(db, admin, user, before, {f: getattr(user, f) for f in fields})
    if user.is_active != was_active:
        log_action(db, admin, f"{'Reactivated' if user.is_active else 'Suspended'} {user.display_name}'s account",
                   "user", user.id, event="reactivated" if user.is_active else "suspended")
    if data.password:
        log_action(db, admin, f"Set a new password for {user.display_name}", "user", user.id,
                   event="password_set", details={"via": "admin"})
    db.commit(); db.refresh(user)
    return user


@router.patch("/me/profile", response_model=schemas.UserPublic)
def update_my_profile(
    data: schemas.ProfileSelfUpdate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth_utils.get_current_user),
):
    """Authenticated user updates their own non-sensitive profile fields."""
    mine = ("country", "bio", "birth_date", "city")
    before = {f: getattr(current_user, f) for f in mine}
    if "country" in data.model_fields_set and data.country is not None:
        current_user.country = data.country.upper() if data.country else None
    if "bio" in data.model_fields_set:
        current_user.bio = data.bio
    if "birth_date" in data.model_fields_set:
        current_user.birth_date = data.birth_date
    if "theme_pref" in data.model_fields_set and data.theme_pref:
        current_user.theme_pref = data.theme_pref
    if "lang_pref" in data.model_fields_set and data.lang_pref:
        current_user.lang_pref = data.lang_pref
    if "city_id" in data.model_fields_set:
        current_user.city_id = data.city_id
        if data.city_id:
            city_obj = db.query(models.City).filter(models.City.id == data.city_id).first()
            if city_obj:
                current_user.city_legacy = city_obj.name
                current_user.timezone    = city_obj.tz
                current_user.timezone_iana = city_obj.tz_iana
        else:
            current_user.city_legacy   = None
            current_user.timezone      = None
            current_user.timezone_iana = None
    after = {"country": current_user.country, "bio": current_user.bio, "birth_date": current_user.birth_date,
             "city": current_user.city_legacy if current_user.city_id else None}
    # One entry per field that changed; the colour scheme and the language are not worth a line.
    log_field_changes(db, current_user, current_user, before, after, own=True)
    db.commit()
    db.refresh(current_user)
    return current_user


@router.get("/{user_id}/profile", response_model=schemas.PlayerProfile)
def player_profile(
    user_id: int,
    game: str = Query("his"),
    db: Session = Depends(get_db),
    viewer: Optional[models.User] = Depends(auth_utils.get_optional_user),
):
    if game not in ("his", "vq", "tm"):
        game = "his"
    user = db.query(models.User).filter(models.User.id == user_id).first()
    if not user: raise HTTPException(status_code=404, detail="User not found")

    # Fetch ALL completed games where user is the current finisher
    all_game_players = (
        db.query(models.GamePlayer).join(models.Game)
        .filter(
            models.GamePlayer.user_id == user_id,
            models.Game.status == models.GameStatus.completed,
            models.Game.game_type == game,
        )
        .order_by(models.Game.completed_at.desc()).all()
    )

    # --- Substitution-aware corrections ---
    # Find all subs in completed games of this type involving this user
    user_subs = (
        db.query(models.GameSubstitution)
        .join(models.Game, models.Game.id == models.GameSubstitution.game_id)
        .filter(
            models.Game.status == models.GameStatus.completed,
            models.Game.game_type == game,
            (models.GameSubstitution.in_user_id == user_id) |
            (models.GameSubstitution.out_user_id == user_id),
        )
        .all()
    )

    # Cache games used by substitutions
    sub_game_ids = {s.game_id for s in user_subs}
    games_cache: dict = {}
    if sub_game_ids:
        for g in db.query(models.Game).filter(models.Game.id.in_(sub_game_ids)).all():
            games_cache[g.id] = g

    # Games where user was subbed IN for a non-winning faction → exclude from user's stats
    in_sub_non_win_ids: set = set()
    # Games where user was subbed OUT from a non-winning faction → add to user's stats
    out_sub_entries: list = []  # (sub, game, finisher_gp)

    for s in user_subs:
        g = games_cache.get(s.game_id)
        if not g or s.turn == 0:      # turn 0: before the game began, whoever came in played it
            continue
        wf = g.winning_faction
        if s.in_user_id == user_id and s.faction != wf:
            in_sub_non_win_ids.add(s.game_id)
        if s.out_user_id == user_id and s.faction != wf:
            finisher_gp = db.query(models.GamePlayer).filter(
                models.GamePlayer.game_id == s.game_id,
                models.GamePlayer.faction == s.faction,
            ).first()
            out_sub_entries.append((s, g, finisher_gp))

    valid_factions = GAME_FACTIONS.get(game, [])
    wins_by_faction  = {f: 0 for f in valid_factions}
    games_by_faction = {f: 0 for f in valid_factions}

    # Count wins/games per faction, excluding non-winning-sub-finisher games
    for gp in all_game_players:
        if gp.game_id in in_sub_non_win_ids:
            continue
        g = gp.game
        faction_str = gp.faction if isinstance(gp.faction, str) else gp.faction.value
        if faction_str in games_by_faction:
            games_by_faction[faction_str] += 1
        if g.winning_faction == faction_str and faction_str in wins_by_faction:
            wins_by_faction[faction_str] += 1

    # Add games where user was the original player (subbed out, non-winning)
    for s, g, finisher_gp in out_sub_entries:
        faction_str = s.faction
        if faction_str in games_by_faction:
            games_by_faction[faction_str] += 1

    # Build effective game list for recent_games
    _epoch = datetime(1970, 1, 1, tzinfo=timezone.utc)

    def _played_at(entry):
        g = entry[2]
        return g.completed_at or g.created_at or _epoch

    effective: list = []
    for gp in all_game_players:
        if gp.game_id in in_sub_non_win_ids:
            continue
        effective.append(("regular", gp, gp.game, None))
    for s, g, finisher_gp in out_sub_entries:
        effective.append(("subbed_out", finisher_gp, g, s))
    effective.sort(key=_played_at, reverse=True)

    recent_games = []
    _recent_gp_ids = [gp.id for _, gp, _, _ in effective[:5] if gp is not None]
    skill_by_gp = {c.game_player_id: c for c in db.query(models.SkillGameChange).filter(
        models.SkillGameChange.game_player_id.in_(_recent_gp_ids),
        models.SkillGameChange.user_id == user_id)} if _recent_gp_ids else {}
    for kind, gp, g, s in effective[:5]:
        _sk = skill_by_gp.get(gp.id) if gp is not None else None
        tournament_name = None
        if g.tournament_id:
            t = db.query(models.Tournament).filter(models.Tournament.id == g.tournament_id).first()
            tournament_name = t.name if t else None
        if kind == "regular":
            faction_str = gp.faction if isinstance(gp.faction, str) else gp.faction.value
            recent_games.append(schemas.PlayerGameEntry(
                game_id=g.id, external_id=g.external_id, game_type=g.game_type or "his",
                faction=gp.faction, final_position=gp.final_position,
                victory_points=gp.victory_points, elo_before=gp.elo_before, elo_after=gp.elo_after,
                skill_before=_sk.before if _sk else None, skill_after=_sk.after if _sk else None,
                won=g.winning_faction == faction_str,
                played_at=g.completed_at or g.created_at, tournament_name=tournament_name,
            ))
        else:  # subbed_out: gp is the finisher's record (contains original player's ELO values)
            recent_games.append(schemas.PlayerGameEntry(
                game_id=g.id, external_id=g.external_id, game_type=g.game_type or "his",
                faction=s.faction,
                final_position=gp.final_position if gp else None,
                victory_points=gp.victory_points if gp else None,
                elo_before=gp.elo_before if gp else None,
                elo_after=gp.elo_after if gp else None,
                skill_before=_sk.before if _sk else None, skill_after=_sk.after if _sk else None,
                won=False,
                played_at=g.completed_at or g.created_at, tournament_name=tournament_name,
            ))

    vp_values = [gp.victory_points for gp in all_game_players if gp.victory_points is not None]
    for s, g, finisher_gp in out_sub_entries:
        if finisher_gp and finisher_gp.victory_points is not None:
            vp_values.append(finisher_gp.victory_points)
    avg_vp = round(sum(vp_values) / len(vp_values), 1) if vp_values else None

    # Tournament history — with per-tournament games/wins counts
    tp_rows = (
        db.query(models.TournamentPlayer)
        .filter(models.TournamentPlayer.user_id == user_id)
        .join(models.Tournament, models.Tournament.id == models.TournamentPlayer.tournament_id)
        .order_by(models.Tournament.created_at.desc())
        .all()
    )
    # Count completed games and wins per tournament for this player
    t_game_rows = (
        db.query(models.Game.tournament_id, models.GamePlayer.faction, models.Game.winning_faction)
        .join(models.GamePlayer, models.GamePlayer.game_id == models.Game.id)
        .filter(
            models.GamePlayer.user_id == user_id,
            models.Game.status == models.GameStatus.completed,
            models.Game.tournament_id.isnot(None),
        )
        .all()
    )
    t_stats: dict = {}
    for tid, faction, winning_faction in t_game_rows:
        s = t_stats.setdefault(tid, {"games": 0, "wins": 0})
        s["games"] += 1
        if faction == winning_faction:
            s["wins"] += 1

    tournament_entries = []
    for tp in tp_rows:
        t = tp.tournament
        stats = t_stats.get(t.id, {"games": 0, "wins": 0})
        tournament_entries.append(schemas.PlayerTournamentEntry(
            tournament_id=t.id,
            tournament_name=t.name,
            series_name=t.series.name if t.series else None,
            series_code=t.series.code if t.series else None,
            game_type=t.game_type or "his",
            season=t.season,
            status=t.status.value,
            final_position=tp.final_position,
            disqualified=tp.disqualified,
            ended_at=t.ended_at,
            games_count=stats["games"],
            wins_count=stats["wins"],
        ))

    user_out = schemas.UserPublic.model_validate(user)
    # Contact details and the members-only part of the profile (city, the
    # timezone that comes from it, date of birth) are visible only to
    # authenticated viewers, as the registration form promises.
    if viewer is None:
        user_out.email = None
        user_out.phone = None
        user_out.city_id = None
        user_out.city = None
        user_out.city_region = None
        user_out.city_lat = None
        user_out.city_lon = None
        user_out.timezone = None
        user_out.timezone_iana = None
        user_out.birth_date = None
    # OpenSkill and its place among the active players rated in this game
    skill_out = None
    rated = (db.query(models.SkillRating)
             .join(models.User, models.User.id == models.SkillRating.user_id)
             .filter(models.SkillRating.game_type == game, models.User.is_active == True)  # noqa: E712
             .all())
    mine = next((sr for sr in rated if sr.user_id == user_id), None)
    if mine:
        value = skill.shown(mine.mu, mine.sigma)
        skill_out = {"shown": value, "mu": mine.mu, "sigma": mine.sigma, "games": mine.games,
                     "rank": 1 + sum(1 for sr in rated if skill.shown(sr.mu, sr.sigma) > value),
                     "of": len(rated)}

    return schemas.PlayerProfile(
        user=user_out,
        skill=skill_out,
        recent_games=recent_games,
        wins_by_faction=wins_by_faction,
        games_by_faction=games_by_faction,
        avg_victory_points=avg_vp,
        tournaments=tournament_entries,
        bio=user.bio,
    )


@router.delete("/{user_id}", status_code=204)
def delete_user(
    user_id: int,
    db: Session = Depends(get_db),
    admin: models.User = Depends(auth_utils.require_admin),
):
    user = db.query(models.User).filter(models.User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    if user.id == admin.id:
        raise HTTPException(status_code=400, detail="You cannot delete your own account")
    if user.role == models.UserRole.admin:
        raise HTTPException(status_code=400, detail="Cannot delete admin accounts")
    game_count = db.query(models.GamePlayer).filter(models.GamePlayer.user_id == user_id).count()
    if game_count > 0:
        raise HTTPException(
            status_code=400,
            detail=f"Cannot delete: player has {game_count} game(s). Remove their games first.",
        )
    sub_count = db.query(models.GameSubstitution).filter(
        (models.GameSubstitution.in_user_id == user_id) |
        (models.GameSubstitution.out_user_id == user_id)
    ).count()
    if sub_count > 0:
        raise HTTPException(
            status_code=400,
            detail=f"Cannot delete: player was involved in {sub_count} substitution(s).",
        )
    karma_count = db.query(models.KarmaVote).filter(
        (models.KarmaVote.voter_id == user_id) |
        (models.KarmaVote.target_id == user_id)
    ).count()
    if karma_count > 0 or (user.karma_yes_before or 0) > 0 or (user.karma_no_before or 0) > 0:
        raise HTTPException(
            status_code=400,
            detail="Cannot delete: player has karma vote history.",
        )
    tourn_count = db.query(models.TournamentPlayer).filter(models.TournamentPlayer.user_id == user_id).count()
    if tourn_count > 0:
        raise HTTPException(
            status_code=400,
            detail=f"Cannot delete: player is registered in {tourn_count} tournament(s). Remove them from tournaments first.",
        )
    log_action(db, admin, f"Deleted user '{user.display_name}' ({user.email})", "user", user_id,
               event="deleted", details={"name": user.display_name, "email": user.email})
    db.query(models.PasswordResetToken).filter(models.PasswordResetToken.user_id == user_id).delete()
    db.delete(user)
    db.commit()

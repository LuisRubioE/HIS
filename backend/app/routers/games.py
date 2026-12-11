from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from sqlalchemy import func as sa_func
from datetime import datetime, timezone
from typing import List, Optional
import math

from ..database import get_db
from .. import models, schemas, skill, auth as auth_utils
from ..models import GAME_FACTIONS, GAME_PLAYER_COUNT, GAME_BASE_ELO, GAME_ELO_ATTR, GAME_STATS_ATTRS
from ..audit import log_action

router = APIRouter(prefix="/api/games", tags=["games"])

# K-factors by final position
# HIS / VQ — 6-player, zero-sum: 400+0-65-100-115-120 = 0
_K_6 = {1: 400, 2: 0, 3: -65, 4: -100, 5: -115, 6: -120}

# TM — 4-player, zero-sum: 250+0-100-150 = 0
_K_4 = {1: 250, 2: 0, 3: -100, 4: -150}


def _build_subs_by_faction(game_id: int, db: Session) -> dict:
    subs = db.query(models.GameSubstitution).filter(
        models.GameSubstitution.game_id == game_id
    ).order_by(models.GameSubstitution.seq).all()
    result: dict = {}
    for s in subs:
        result.setdefault(s.faction, []).append(s)
    return result


def _elo_recipient(faction: str, winning_faction: str, subs_by_faction: dict, finisher_uid: int) -> int:
    """Who gets ELO/stats for this faction: finisher if won, original player if lost.
    A substitution in turn 0 (before the game began) is not one: whoever came in
    is the original player (Cup Season 1, C025: Justin Rice for David Garcia)."""
    f_subs = [s for s in subs_by_faction.get(faction, []) if s.turn != 0]
    if not f_subs:
        return finisher_uid
    return finisher_uid if faction == winning_faction else f_subs[0].out_user_id


def _player_intervals(game_id: int, db: Session) -> dict:
    """Returns {user_id: (start_seq, end_seq_or_None)} for every player who touched this game."""
    subs = db.query(models.GameSubstitution).filter(
        models.GameSubstitution.game_id == game_id
    ).order_by(models.GameSubstitution.seq).all()
    game_players = db.query(models.GamePlayer).filter(
        models.GamePlayer.game_id == game_id
    ).all()
    intervals: dict = {gp.user_id: [0, None] for gp in game_players}
    for s in subs:
        if s.out_user_id not in intervals:
            intervals[s.out_user_id] = [0, s.seq]
        else:
            intervals[s.out_user_id][1] = s.seq
        if s.in_user_id not in intervals:
            intervals[s.in_user_id] = [s.seq, None]
        else:
            intervals[s.in_user_id][0] = s.seq
    return {uid: (s, e) for uid, (s, e) in intervals.items()}


def _coexist(a: tuple, b: tuple) -> bool:
    """True if two play-intervals overlap (strict inequality, None = infinity)."""
    a_start, a_end = a
    b_start, b_end = b
    return ((b_end is None) or (a_start < b_end)) and ((a_end is None) or (b_start < a_end))


def _recalculate_ratings_for_game(db: Session, game_type: str) -> None:
    """Recalculate ELO ratings for one game type from scratch."""
    completed_games = (
        db.query(models.Game)
        .filter(
            models.Game.status == models.GameStatus.completed,
            models.Game.game_type == game_type,
        )
        .all()
    )
    total = len(completed_games)

    elo_attr  = GAME_ELO_ATTR[game_type]
    base_elo  = GAME_BASE_ELO[game_type]
    n_players = GAME_PLAYER_COUNT[game_type]
    K         = _K_4 if game_type == "tm" else _K_6
    played_attr, won_attr = GAME_STATS_ATTRS[game_type]

    # Reset per-game ELO to base AND stats counters to zero for all users. We
    # rebuild both from the source of truth (GamePlayer + Game) below, which
    # also self-heals any double-increments left behind by an earlier retried
    # report_result call.
    all_users = db.query(models.User).all()
    user_obj: dict[int, models.User] = {u.id: u for u in all_users}
    ratings:   dict[int, float]      = {u.id: base_elo for u in all_users}
    for u in all_users:
        setattr(u, elo_attr, base_elo)
        setattr(u, played_attr, 0)
        setattr(u, won_attr, 0)

    if total == 0:
        skill.recompute(db, game_type, [])
        return

    # Faction win counts across completed games of this type
    faction_wins: dict[str, int] = {}
    for g in completed_games:
        if g.winning_faction:
            f = g.winning_faction if isinstance(g.winning_faction, str) else g.winning_faction.value
            faction_wins[f] = faction_wins.get(f, 0) + 1

    # Process games oldest-first by actual completion date
    _epoch  = datetime(1970, 1, 1, tzinfo=timezone.utc)
    ordered = sorted(completed_games, key=lambda g: g.completed_at or g.reported_at or _epoch)

    # Batch-load all substitutions AND all players for these games in two
    # queries total, instead of one-per-game later. On sites with hundreds of
    # completed games this is the difference between "instant" and "20s+".
    valid_ids = [g.id for g in ordered if g.winning_faction]
    all_game_subs = db.query(models.GameSubstitution).filter(
        models.GameSubstitution.game_id.in_(valid_ids)
    ).order_by(models.GameSubstitution.seq).all() if valid_ids else []
    subs_by_game_id: dict = {}
    for s in all_game_subs:
        subs_by_game_id.setdefault(s.game_id, {}).setdefault(s.faction, []).append(s)

    all_gps = db.query(models.GamePlayer).filter(
        models.GamePlayer.game_id.in_(valid_ids)
    ).all() if valid_ids else []
    gps_by_game_id: dict[int, list[models.GamePlayer]] = {}
    for gp in all_gps:
        gps_by_game_id.setdefault(gp.game_id, []).append(gp)

    skill_entries: list = []   # the same games, for the OpenSkill (app/skill.py)
    for game in ordered:
        if not game.winning_faction:
            continue
        gps = gps_by_game_id.get(game.id, [])
        if len(gps) != n_players:
            continue

        # R = 1 / sqrt(win_pct × n_players)
        wf = game.winning_faction if isinstance(game.winning_faction, str) else game.winning_faction.value
        win_pct = faction_wins.get(wf, 0) / total
        R = 1.0 / math.sqrt(win_pct * n_players)

        sbf = subs_by_game_id.get(game.id, {})
        recipients = {gp.id: _elo_recipient(gp.faction, wf, sbf, gp.user_id) for gp in gps}
        skill_entries.append([(gp, recipients[gp.id], gp.faction, gp.final_position) for gp in gps])
        before = {gp.id: ratings.get(recipients[gp.id], base_elo) for gp in gps}
        avg    = sum(before.values()) / n_players

        for gp in gps:
            rid = recipients[gp.id]
            gp.elo_before = before[gp.id]
            k = K.get(gp.final_position, 0)
            delta = k * R + (avg - before[gp.id]) / 12
            gp.elo_after = before[gp.id] + delta
            ratings[rid] = gp.elo_after
            u = user_obj.get(rid)
            if u:
                setattr(u, elo_attr, gp.elo_after)
                # Rebuild stats counters as we go — one game contributes +1 to
                # games_played for the recipient, and +1 to games_won if their
                # faction is the winning one.
                setattr(u, played_attr, getattr(u, played_attr) + 1)
                if gp.faction == wf:
                    setattr(u, won_attr, getattr(u, won_attr) + 1)

    skill.recompute(db, game_type, skill_entries)


def _recompute_karma_scores(db: Session, target_ids) -> None:
    """Recompute karma_score for the given users from their remaining votes.

    Mirrors the calculation in routers/karma.py. Called after a game's votes
    are removed so the deleted game doesn't leave inflated scores behind.
    """
    for target_id in target_ids:
        user = db.query(models.User).filter(models.User.id == target_id).first()
        if not user:
            continue
        votes = db.query(models.KarmaVote).filter(models.KarmaVote.target_id == target_id).all()
        yes_count   = sum(1 for v in votes if v.would_play_again) + (user.karma_yes_before or 0)
        total_count = len(votes) + (user.karma_yes_before or 0) + (user.karma_no_before or 0)
        user.karma_score = round(yes_count / total_count * 100, 1) if total_count > 0 else None


def _recalculate_all_ratings(db: Session) -> None:
    """Recalculate ELO for every game type."""
    for gt in models.GameType:
        _recalculate_ratings_for_game(db, gt.value)


def _user_name(user_id: int | None, db: Session) -> str | None:
    if not user_id:
        return None
    u = db.query(models.User).filter(models.User.id == user_id).first()
    return u.display_name if u else "?"


def _game_label(game: models.Game) -> str:
    """Human-readable game reference prioritising the external code."""
    if game.external_id:
        return f"'{game.external_id}' (#{game.id})"
    return f"#{game.id}"


def _game_out(game: models.Game, db: Session) -> schemas.GameOut:
    game_players = db.query(models.GamePlayer).filter(models.GamePlayer.game_id == game.id).all()
    game_players_sorted = sorted(game_players, key=lambda gp: (gp.final_position or 99, gp.id))

    # Build a user lookup for all referenced user IDs
    all_uids: set[int] = {gp.user_id for gp in game_players}
    subs = db.query(models.GameSubstitution).filter(
        models.GameSubstitution.game_id == game.id
    ).order_by(models.GameSubstitution.seq).all()
    for s in subs:
        all_uids.update([s.out_user_id, s.in_user_id, s.substituted_by_id])
    if game.reported_by_id:
        all_uids.add(game.reported_by_id)
    if game.edited_by_id:
        all_uids.add(game.edited_by_id)
    users_map = {u.id: u for u in db.query(models.User).filter(models.User.id.in_(all_uids)).all()} if all_uids else {}

    skill_by_gp = {c.game_player_id: c for c in db.query(models.SkillGameChange).filter(
        models.SkillGameChange.game_player_id.in_([gp.id for gp in game_players]))} if game_players else {}
    # While a game is not completed its table shows everyone's current OpenSkill
    now_skill = (skill.shown_by_user(db, game.game_type or "his")
                 if game.status != models.GameStatus.completed else {})
    players_out = []
    for gp in game_players_sorted:
        u = users_map.get(gp.user_id)
        sk = skill_by_gp.get(gp.id)
        players_out.append(schemas.GamePlayerOut(
            user_id=gp.user_id,
            name=u.display_name if u else "?",
            country=u.country if u else None,
            faction=gp.faction,
            final_position=gp.final_position,
            victory_points=gp.victory_points,
            elo_before=gp.elo_before,
            elo_after=gp.elo_after,
            skill_before=sk.before if sk else None,
            skill_after=sk.after if sk else None,
            skill_now=now_skill.get(gp.user_id) if game.status != models.GameStatus.completed else None,
        ))

    substitutions_out = [
        schemas.SubstitutionOut(
            id=s.id,
            faction=s.faction,
            out_user_id=s.out_user_id,
            out_user_name=users_map[s.out_user_id].display_name if s.out_user_id in users_map else "?",
            in_user_id=s.in_user_id,
            in_user_name=users_map[s.in_user_id].display_name if s.in_user_id in users_map else "?",
            seq=s.seq,
            turn=s.turn,
            helped=bool(s.helped),
            created_at=s.created_at,
        )
        for s in subs
    ]

    tournament_name = None
    if game.tournament_id:
        t = db.query(models.Tournament).filter(models.Tournament.id == game.tournament_id).first()
        tournament_name = t.name if t else None

    rb = users_map.get(game.reported_by_id)
    eb = users_map.get(game.edited_by_id)

    tm_name: str | None = None
    if game.table_moderator_id:
        if game.table_moderator_id in users_map:
            tm_name = users_map[game.table_moderator_id].display_name
        else:
            tmu = db.query(models.User).filter(models.User.id == game.table_moderator_id).first()
            tm_name = tmu.display_name if tmu else "?"

    return schemas.GameOut(
        id=game.id,
        external_id=game.external_id,
        game_type=game.game_type or "his",
        created_by_id=game.created_by_id,
        status=game.status,
        winning_faction=game.winning_faction,
        turn_ended=game.turn_ended,
        victory_type=game.victory_type,
        notes=game.notes,
        tournament_id=game.tournament_id,
        tournament_name=tournament_name,
        created_at=game.created_at,
        completed_at=game.completed_at,
        reported_by_id=game.reported_by_id,
        reported_by_name=rb.display_name if rb else None,
        reported_at=game.reported_at,
        edited_by_id=game.edited_by_id,
        edited_by_name=eb.display_name if eb else None,
        edited_at=game.edited_at,
        table_moderator_id=game.table_moderator_id,
        table_moderator_name=tm_name,
        stage=game.stage,
        players=players_out,
        substitutions=substitutions_out,
    )


@router.post("/", response_model=schemas.GameOut, status_code=201)
def create_game(
    data: schemas.GameCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth_utils.get_current_user),
):
    for p in data.players:
        player = db.query(models.User).filter(
            models.User.id == p.user_id, models.User.is_active == True
        ).first()
        if not player:
            raise HTTPException(status_code=404, detail=f"Player {p.user_id} not found")
        if player.email.endswith("@no-email.his"):
            raise HTTPException(
                status_code=422,
                detail=f"Player '{player.display_name}' has no real email and cannot join new games. Update their email first.",
            )

    if data.external_id:
        conflict = db.query(models.Game).filter(
            models.Game.external_id == data.external_id,
            models.Game.game_type == data.game_type.value,
        ).first()
        if conflict:
            raise HTTPException(
                status_code=409,
                detail=f"A {data.game_type.value.upper()} game with code '{data.external_id}' already exists (#{conflict.id})",
            )

    if data.tournament_id:
        t = db.query(models.Tournament).filter(models.Tournament.id == data.tournament_id).first()
        if not t:
            raise HTTPException(status_code=404, detail="Tournament not found")
        if t.status != models.TournamentStatus.in_progress:
            raise HTTPException(status_code=400, detail="Tournament is not currently active")
        if t.game_type != "multigame" and t.game_type != data.game_type.value:
            raise HTTPException(
                status_code=400,
                detail=f"This tournament is for {t.game_type.upper()} games only",
            )

    elo_attr = GAME_ELO_ATTR[data.game_type.value]

    # Resolve optional table moderator (only meaningful for tournament games)
    table_mod_id: int | None = None
    if data.table_moderator_id:
        is_privileged = current_user.role in (models.UserRole.admin, models.UserRole.moderator)
        if not is_privileged:
            raise HTTPException(status_code=403, detail="Only admins/mods can assign a table moderator")
        tmu = db.query(models.User).filter(
            models.User.id == data.table_moderator_id, models.User.is_active == True
        ).first()
        if not tmu:
            raise HTTPException(status_code=404, detail="Table moderator user not found")
        table_mod_id = tmu.id

    game = models.Game(
        game_type=data.game_type.value,
        created_by_id=current_user.id,
        status=models.GameStatus.in_progress,
        external_id=data.external_id or None,
        tournament_id=data.tournament_id,
        notes=data.notes,
        table_moderator_id=table_mod_id,
        stage=(data.stage or "").strip() or None,
    )
    db.add(game)
    db.flush()

    for p in data.players:
        user = db.query(models.User).filter(models.User.id == p.user_id).first()
        gp = models.GamePlayer(
            game_id=game.id,
            user_id=p.user_id,
            faction=p.faction,
            elo_before=getattr(user, elo_attr),
        )
        db.add(gp)

    log_action(db, current_user, f"Created game {_game_label(game)} ({game.game_type.upper()})", "game", game.id)
    db.commit()
    db.refresh(game)
    return _game_out(game, db)


@router.post("/{game_id}/result", response_model=schemas.GameOut)
def report_result(
    game_id: int,
    result: schemas.GameResult,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth_utils.get_current_user),
):
    # Row lock: if the client's first attempt timed out on the network side but
    # the request is still processing on the server, a retry could double-count
    # games_played/won and write duplicate audit entries. Locking serializes
    # concurrent reports for the same game so the second one sees the completed
    # status below and returns the finished game instead of re-running it.
    game = (
        db.query(models.Game)
        .filter(models.Game.id == game_id)
        .with_for_update()
        .first()
    )
    if not game:
        raise HTTPException(status_code=404, detail="Game not found")
    if game.status == models.GameStatus.completed:
        # Idempotent: the previous attempt already committed. Return the game
        # as it is now — matches the successful-write path the client expected.
        db.commit()
        return _game_out(game, db)
    if game.status != models.GameStatus.in_progress:
        raise HTTPException(status_code=400, detail="Game is not in progress")

    game_players = db.query(models.GamePlayer).filter(models.GamePlayer.game_id == game_id).all()

    gp_ids = {gp.user_id for gp in game_players}
    is_privileged = current_user.role in (models.UserRole.admin, models.UserRole.moderator)
    is_table_mod = game.table_moderator_id == current_user.id
    if current_user.id not in gp_ids and not is_privileged and not is_table_mod:
        raise HTTPException(
            status_code=403,
            detail="Only a player in this game, the table moderator, or an admin/mod can report the result",
        )

    res_ids = {r.user_id for r in result.player_results}
    if gp_ids != res_ids:
        raise HTTPException(
            status_code=400,
            detail="Result must include all players of this game",
        )

    gt = game.game_type or "his"
    n_players = GAME_PLAYER_COUNT.get(gt, 6)
    if len(result.player_results) != n_players:
        raise HTTPException(
            status_code=400,
            detail=f"This {gt.upper()} game requires {n_players} player results",
        )

    result_map = {r.user_id: r for r in result.player_results}
    winner_result = next(r for r in result.player_results if r.final_position == 1)
    winner_gp     = next(gp for gp in game_players if gp.user_id == winner_result.user_id)

    for gp in game_players:
        r = result_map[gp.user_id]
        gp.final_position = r.final_position
        gp.victory_points = r.victory_points

    winner_faction = winner_gp.faction
    # Stats counters (games_played/won) are rebuilt from scratch by
    # _recalculate_ratings_for_game() below, so no manual increment here.

    now = datetime.now(timezone.utc)
    game.status          = models.GameStatus.completed
    game.winning_faction = winner_gp.faction
    game.turn_ended      = result.turn_ended
    game.victory_type    = result.victory_type.value
    game.completed_at    = now
    game.reported_by_id  = current_user.id
    game.reported_at     = now
    game.karma_eligible  = True
    if result.notes:
        game.notes = result.notes

    db.flush()
    _recalculate_ratings_for_game(db, gt)
    log_action(db, current_user, f"Reported result for game {_game_label(game)} (winner: {game.winning_faction})", "game", game_id)
    db.commit()
    db.refresh(game)
    return _game_out(game, db)


@router.put("/{game_id}/result", response_model=schemas.GameOut)
def edit_result(
    game_id: int,
    result: schemas.GameResult,
    db: Session = Depends(get_db),
    moderator: models.User = Depends(auth_utils.require_moderator_or_admin),
):
    game = (
        db.query(models.Game)
        .filter(models.Game.id == game_id)
        .with_for_update()
        .first()
    )
    if not game:
        raise HTTPException(status_code=404, detail="Game not found")
    if game.status != models.GameStatus.completed:
        raise HTTPException(status_code=400, detail="Game is not completed")

    game_players = db.query(models.GamePlayer).filter(models.GamePlayer.game_id == game_id).all()

    gp_ids  = {gp.user_id for gp in game_players}
    res_ids = {r.user_id for r in result.player_results}
    if gp_ids != res_ids:
        raise HTTPException(
            status_code=400,
            detail="Result must include all players of this game",
        )

    gt = game.game_type or "his"
    result_map     = {r.user_id: r for r in result.player_results}
    new_winner_uid = next(r.user_id for r in result.player_results if r.final_position == 1)
    old_winner_gp  = next((gp for gp in game_players if gp.final_position == 1), None)
    old_winner_uid = old_winner_gp.user_id if old_winner_gp else None

    for gp in game_players:
        r = result_map[gp.user_id]
        gp.final_position = r.final_position
        gp.victory_points = r.victory_points

    # Stats counters are rebuilt from scratch by the recalc below.

    new_winner_gp        = next(gp for gp in game_players if gp.user_id == new_winner_uid)
    game.winning_faction = new_winner_gp.faction
    game.turn_ended      = result.turn_ended
    game.victory_type    = result.victory_type.value
    if result.notes is not None:
        game.notes = result.notes
    game.edited_by_id = moderator.id
    game.edited_at    = datetime.now(timezone.utc)

    db.flush()
    _recalculate_ratings_for_game(db, gt)
    log_action(db, moderator, f"Edited result for game {_game_label(game)} (winner: {game.winning_faction})", "game", game_id)
    db.commit()
    db.refresh(game)
    return _game_out(game, db)


@router.post("/{game_id}/reopen", response_model=schemas.GameOut)
def reopen_game(
    game_id: int,
    db: Session = Depends(get_db),
    moderator: models.User = Depends(auth_utils.require_moderator_or_admin),
):
    game = (
        db.query(models.Game)
        .filter(models.Game.id == game_id)
        .with_for_update()
        .first()
    )
    if not game:
        raise HTTPException(status_code=404, detail="Game not found")
    if game.status != models.GameStatus.completed:
        raise HTTPException(status_code=400, detail="Game is not completed")

    gt = game.game_type or "his"
    game_players = db.query(models.GamePlayer).filter(models.GamePlayer.game_id == game_id).all()

    # Clear per-player result fields; stats counters are rebuilt from scratch
    # by the recalc below (this game will no longer be counted since its status
    # goes back to in_progress).
    for gp in game_players:
        gp.final_position = None
        gp.victory_points = None
        gp.elo_before = None
        gp.elo_after = None

    game.status          = models.GameStatus.in_progress
    game.winning_faction = None
    game.turn_ended      = None
    game.victory_type    = None
    game.completed_at    = None
    game.reported_by_id  = None
    game.reported_at     = None
    game.edited_by_id    = None
    game.edited_at       = None

    db.flush()
    _recalculate_ratings_for_game(db, gt)
    log_action(db, moderator, f"Reopened game {_game_label(game)}", "game", game_id)
    db.commit()
    db.refresh(game)
    return _game_out(game, db)


@router.patch("/{game_id}", response_model=schemas.GameOut)
def patch_game(
    game_id: int,
    data: schemas.GamePatch,
    db: Session = Depends(get_db),
    moderator: models.User = Depends(auth_utils.require_moderator_or_admin),
):
    game = db.query(models.Game).filter(models.Game.id == game_id).first()
    if not game:
        raise HTTPException(status_code=404, detail="Game not found")

    gt = game.game_type or "his"

    # --- Simple field edits ---
    if data.notes is not None:
        game.notes = data.notes
    if data.external_id is not None:
        game.external_id = data.external_id or None
    if data.tournament_id is not None:
        game.tournament_id = data.tournament_id if data.tournament_id > 0 else None
    if data.stage is not None:
        game.stage = data.stage.strip() or None
    if data.table_moderator_id is not None:
        if data.table_moderator_id <= 0:
            game.table_moderator_id = None
        else:
            tmu = db.query(models.User).filter(
                models.User.id == data.table_moderator_id, models.User.is_active == True
            ).first()
            if not tmu:
                raise HTTPException(status_code=404, detail="Table moderator user not found")
            game.table_moderator_id = tmu.id

    # --- Player / faction reassignment ---
    needs_recalc = False
    if data.players is not None:
        expected_count = GAME_PLAYER_COUNT[gt]
        valid_factions = set(GAME_FACTIONS[gt])
        if len(data.players) != expected_count:
            raise HTTPException(status_code=422, detail=f"A {gt.upper()} game requires exactly {expected_count} players")
        factions = [p.faction.value for p in data.players]
        if set(factions) != valid_factions:
            raise HTTPException(status_code=422, detail=f"Invalid faction selection for {gt.upper()}")
        if len(set(p.user_id for p in data.players)) != expected_count:
            raise HTTPException(status_code=422, detail="Duplicate players are not allowed")
        for p in data.players:
            pl = db.query(models.User).filter(models.User.id == p.user_id, models.User.is_active == True).first()
            if not pl:
                raise HTTPException(status_code=404, detail=f"Player {p.user_id} not found")
            if pl.email.endswith("@no-email.his"):
                raise HTTPException(status_code=422, detail=f"Player '{pl.display_name}' has no real email")

        old_gps = db.query(models.GamePlayer).filter(models.GamePlayer.game_id == game_id).all()
        elo_attr = GAME_ELO_ATTR[gt]

        if game.status == models.GameStatus.completed:
            # Preserve per-faction positions/VPs; recompute stats
            played_attr, won_attr = GAME_STATS_ATTRS[gt]
            old_winner_faction = game.winning_faction
            sbf = _build_subs_by_faction(game_id, db)
            faction_pos = {gp.faction: gp.final_position for gp in old_gps}
            faction_vp  = {gp.faction: gp.victory_points  for gp in old_gps}

            # Remove old stats (substitution-aware)
            for gp in old_gps:
                rid = _elo_recipient(gp.faction, old_winner_faction, sbf, gp.user_id)
                u = db.query(models.User).filter(models.User.id == rid).first()
                if u:
                    setattr(u, played_attr, max(0, getattr(u, played_attr) - 1))
                    if gp.faction == old_winner_faction:
                        setattr(u, won_attr, max(0, getattr(u, won_attr) - 1))

            db.query(models.GameSubstitution).filter(models.GameSubstitution.game_id == game_id).delete()
            for gp in old_gps:
                db.delete(gp)
            db.flush()

            new_winner_uid = None
            for p in data.players:
                pos = faction_pos.get(p.faction.value)
                u = db.query(models.User).filter(models.User.id == p.user_id).first()
                db.add(models.GamePlayer(
                    game_id=game_id, user_id=p.user_id, faction=p.faction.value,
                    final_position=pos, victory_points=faction_vp.get(p.faction.value),
                    elo_before=getattr(u, elo_attr) if u else None,
                ))
                if pos == 1:
                    new_winner_uid = p.user_id
                    game.winning_faction = p.faction.value
            db.flush()

            for p in data.players:
                u = db.query(models.User).filter(models.User.id == p.user_id).first()
                if u:
                    setattr(u, played_attr, getattr(u, played_attr) + 1)
                    if p.user_id == new_winner_uid:
                        setattr(u, won_attr, getattr(u, won_attr) + 1)
            needs_recalc = True
        else:
            db.query(models.GameSubstitution).filter(models.GameSubstitution.game_id == game_id).delete()
            for gp in old_gps:
                db.delete(gp)
            db.flush()
            for p in data.players:
                u = db.query(models.User).filter(models.User.id == p.user_id).first()
                db.add(models.GamePlayer(
                    game_id=game_id, user_id=p.user_id, faction=p.faction.value,
                    elo_before=getattr(u, elo_attr) if u else None,
                ))

    game.edited_by_id = moderator.id
    game.edited_at    = datetime.now(timezone.utc)

    if needs_recalc:
        db.flush()
        _recalculate_ratings_for_game(db, gt)

    log_action(db, moderator, f"Edited details of game {_game_label(game)}", "game", game_id)
    db.commit()
    db.refresh(game)
    return _game_out(game, db)


@router.delete("/{game_id}", status_code=204)
def delete_game(
    game_id: int,
    db: Session = Depends(get_db),
    moderator: models.User = Depends(auth_utils.require_moderator_or_admin),
):
    game = db.query(models.Game).filter(models.Game.id == game_id).first()
    if not game:
        raise HTTPException(status_code=404, detail="Game not found")

    gt = game.game_type or "his"
    # Capture the status before the row is deleted — reading game.status after
    # db.delete() is unreliable once the instance is expired.
    was_completed = game.status == models.GameStatus.completed
    game_players = db.query(models.GamePlayer).filter(models.GamePlayer.game_id == game_id).all()

    if was_completed:
        played_attr, won_attr = GAME_STATS_ATTRS[gt]
        old_winner_faction = game.winning_faction
        sbf = _build_subs_by_faction(game_id, db)
        for gp in game_players:
            rid = _elo_recipient(gp.faction, old_winner_faction, sbf, gp.user_id)
            user = db.query(models.User).filter(models.User.id == rid).first()
            if user:
                setattr(user, played_attr, max(0, getattr(user, played_attr) - 1))
                if gp.faction == old_winner_faction:
                    setattr(user, won_attr, max(0, getattr(user, won_attr) - 1))

    log_action(db, moderator, f"Deleted game {_game_label(game)} ({gt.upper()}, status: {game.status.value})", "game", game_id)

    # Every table referencing games.id has to be cleared first, or the FK
    # constraints abort the DELETE with an opaque 500. Games started from the
    # lobby are the common case: lobby_tables.game_id points straight at them.
    db.query(models.GameSubstitution).filter(
        models.GameSubstitution.game_id == game_id
    ).delete(synchronize_session=False)

    # Karma votes are meaningless without their game and their FK is NOT NULL,
    # so they go. Note whose scores are affected to recompute them afterwards.
    karma_targets = {
        row[0] for row in
        db.query(models.KarmaVote.target_id).filter(models.KarmaVote.game_id == game_id).all()
    }
    db.query(models.KarmaVote).filter(
        models.KarmaVote.game_id == game_id
    ).delete(synchronize_session=False)

    # Nullable FKs: keep the rows, just unlink them. A lobby table whose game
    # is deleted goes back to "cancelled" so its F-code can be reused.
    db.query(models.LobbyTable).filter(models.LobbyTable.game_id == game_id).update(
        {"game_id": None, "status": "cancelled"}, synchronize_session=False
    )
    # An achievement stays earned — it only loses the "at which table" link.
    db.query(models.UserAchievement).filter(models.UserAchievement.game_id == game_id).update(
        {"game_id": None}, synchronize_session=False
    )

    for gp in game_players:
        db.delete(gp)
    db.flush()
    db.delete(game)
    db.flush()

    if karma_targets:
        _recompute_karma_scores(db, karma_targets)
    if was_completed:
        _recalculate_ratings_for_game(db, gt)

    db.commit()


@router.post("/recalculate-ratings")
def recalculate_ratings(
    db: Session = Depends(get_db),
    _: models.User = Depends(auth_utils.require_admin),
):
    _recalculate_all_ratings(db)
    db.commit()
    return {"message": "Ratings recalculated successfully"}


@router.get("/", response_model=List[schemas.GameOut])
def list_games(
    skip: int = Query(0, ge=0),
    # Cap kept generous: some views (full history / stats) legitimately request
    # up to a couple thousand rows. The bound just blocks absurd values.
    limit: int = Query(20, ge=1, le=5000),
    game: Optional[str] = Query(None, description="Filter by game type: his, vq, tm"),
    user_id: Optional[int] = Query(None, description="Filter to games where this player participated"),
    tournament_id: Optional[int] = Query(None, description="Filter to games in this tournament"),
    status: Optional[str] = Query(None, description="Filter by status: in_progress, completed"),
    moderator_id: Optional[int] = Query(None, description="Filter to games where this user is table moderator"),
    db: Session = Depends(get_db),
):
    from collections import defaultdict
    q = db.query(models.Game)
    if game and game in ("his", "vq", "tm"):
        q = q.filter(models.Game.game_type == game)
    if user_id:
        q = q.join(models.GamePlayer, models.GamePlayer.game_id == models.Game.id) \
             .filter(models.GamePlayer.user_id == user_id)
    if tournament_id:
        q = q.filter(models.Game.tournament_id == tournament_id)
    if status and status in ("in_progress", "completed", "pending"):
        q = q.filter(models.Game.status == status)
    if moderator_id:
        q = q.filter(models.Game.table_moderator_id == moderator_id)
    sort_date = sa_func.coalesce(models.Game.completed_at, models.Game.created_at)
    games = q.order_by(sort_date.desc()).offset(skip).limit(limit).all()
    if not games:
        return []

    game_ids = [g.id for g in games]

    # Batch-load all game players in one query
    all_gps = db.query(models.GamePlayer).filter(
        models.GamePlayer.game_id.in_(game_ids)
    ).all()
    gps_by_game: dict = defaultdict(list)
    for gp in all_gps:
        gps_by_game[gp.game_id].append(gp)

    # Batch-load all referenced users (players + reported/edited/moderator-by)
    player_uids = {gp.user_id for gp in all_gps}
    meta_uids = {g.reported_by_id for g in games if g.reported_by_id} | \
                {g.edited_by_id for g in games if g.edited_by_id} | \
                {g.table_moderator_id for g in games if g.table_moderator_id}
    all_uids = player_uids | meta_uids
    users_map = {u.id: u for u in db.query(models.User).filter(
        models.User.id.in_(all_uids)
    ).all()} if all_uids else {}

    # Batch-load all referenced tournaments
    t_ids = {g.tournament_id for g in games if g.tournament_id}
    tournaments_map = {t.id: t for t in db.query(models.Tournament).filter(
        models.Tournament.id.in_(t_ids)
    ).all()} if t_ids else {}

    # Batch-load substitutions
    all_subs = db.query(models.GameSubstitution).filter(
        models.GameSubstitution.game_id.in_(game_ids)
    ).order_by(models.GameSubstitution.game_id, models.GameSubstitution.seq).all()
    subs_by_game: dict = defaultdict(list)
    for s in all_subs:
        subs_by_game[s.game_id].append(s)
    # Add substitution user IDs to users_map if missing
    sub_uids = {uid for s in all_subs for uid in (s.out_user_id, s.in_user_id, s.substituted_by_id)}
    missing_uids = sub_uids - set(users_map.keys())
    if missing_uids:
        extra = db.query(models.User).filter(models.User.id.in_(missing_uids)).all()
        users_map.update({u.id: u for u in extra})

    result = []
    for g in games:
        gps_sorted = sorted(gps_by_game[g.id], key=lambda gp: (gp.final_position or 99, gp.id))
        players_out = [
            schemas.GamePlayerOut(
                user_id=gp.user_id,
                name=users_map[gp.user_id].display_name if gp.user_id in users_map else "?",
                country=users_map[gp.user_id].country if gp.user_id in users_map else None,
                faction=gp.faction,
                final_position=gp.final_position,
                victory_points=gp.victory_points,
                elo_before=gp.elo_before,
                elo_after=gp.elo_after,
            )
            for gp in gps_sorted
        ]
        substitutions_out = [
            schemas.SubstitutionOut(
                id=s.id,
                faction=s.faction,
                out_user_id=s.out_user_id,
                out_user_name=users_map[s.out_user_id].display_name if s.out_user_id in users_map else "?",
                in_user_id=s.in_user_id,
                in_user_name=users_map[s.in_user_id].display_name if s.in_user_id in users_map else "?",
                seq=s.seq,
                turn=s.turn,
                helped=bool(s.helped),
                created_at=s.created_at,
            )
            for s in subs_by_game[g.id]
        ]
        t_name = tournaments_map[g.tournament_id].name if g.tournament_id and g.tournament_id in tournaments_map else None
        rb = users_map.get(g.reported_by_id)
        eb = users_map.get(g.edited_by_id)
        tm = users_map.get(g.table_moderator_id)
        result.append(schemas.GameOut(
            id=g.id, external_id=g.external_id, game_type=g.game_type or "his",
            created_by_id=g.created_by_id, status=g.status,
            winning_faction=g.winning_faction, turn_ended=g.turn_ended,
            victory_type=g.victory_type, notes=g.notes,
            tournament_id=g.tournament_id, tournament_name=t_name,
            created_at=g.created_at, completed_at=g.completed_at,
            reported_by_id=g.reported_by_id,
            reported_by_name=rb.display_name if rb else None,
            reported_at=g.reported_at,
            edited_by_id=g.edited_by_id,
            edited_by_name=eb.display_name if eb else None,
            edited_at=g.edited_at,
            table_moderator_id=g.table_moderator_id,
            table_moderator_name=tm.display_name if tm else None,
            players=players_out,
            substitutions=substitutions_out,
        ))
    return result


@router.post("/{game_id}/substitutions", response_model=schemas.GameOut)
def add_substitution(
    game_id: int,
    data: schemas.SubstituteIn,
    db: Session = Depends(get_db),
    moderator: models.User = Depends(auth_utils.require_admin),
):
    """Record a player substitution for a faction: in an in-progress game, or
    afterwards in a finished one (to bring an old game's record up to date).
    In a finished game the ratings of its title are recalculated, since who
    gets a faction's result depends on its substitutions (_elo_recipient)."""
    game = db.query(models.Game).filter(models.Game.id == game_id).first()
    if not game:
        raise HTTPException(status_code=404, detail="Game not found")
    if game.status not in (models.GameStatus.in_progress, models.GameStatus.completed):
        raise HTTPException(status_code=400, detail="Substitutions can only be added to in-progress or finished games")
    finished = game.status == models.GameStatus.completed

    # Validate faction is actually in this game
    gp = db.query(models.GamePlayer).filter(
        models.GamePlayer.game_id == game_id,
        models.GamePlayer.faction == data.faction,
    ).first()
    if not gp:
        raise HTTPException(status_code=400, detail=f"Faction '{data.faction}' is not part of this game")

    # Validate the incoming player exists and is active
    in_user = db.query(models.User).filter(
        models.User.id == data.in_user_id,
        models.User.is_active == True,
    ).first()
    if not in_user:
        raise HTTPException(status_code=404, detail="Incoming player not found")
    if not finished and in_user.email.endswith("@no-email.his"):
        raise HTTPException(status_code=422, detail=f"Player '{in_user.display_name}' has no real email")

    # The current player for this faction is the out_user
    out_user_id = gp.user_id

    if data.in_user_id == out_user_id:
        raise HTTPException(status_code=400, detail="Cannot substitute a player with themselves")

    # Check the incoming player is not already active in this game (in any faction)
    already_in = db.query(models.GamePlayer).filter(
        models.GamePlayer.game_id == game_id,
        models.GamePlayer.user_id == data.in_user_id,
    ).first()
    if already_in:
        raise HTTPException(status_code=400, detail=f"Player '{in_user.display_name}' is already in this game")

    # Determine next seq for this game
    last_seq = db.query(sa_func.max(models.GameSubstitution.seq)).filter(
        models.GameSubstitution.game_id == game_id
    ).scalar() or 0

    sub = models.GameSubstitution(
        game_id=game_id,
        faction=data.faction,
        out_user_id=out_user_id,
        in_user_id=data.in_user_id,
        substituted_by_id=moderator.id,
        seq=last_seq + 1,
        turn=data.turn,
        helped=data.helped,
    )
    db.add(sub)

    # Update the game_players row so the new player is the active one
    gp.user_id = data.in_user_id

    out_user = db.query(models.User).filter(models.User.id == out_user_id).first()
    log_action(
        db, moderator,
        f"Substitution in game {_game_label(game)}: {data.faction} "
        f"{out_user.display_name if out_user else out_user_id} → {in_user.display_name}"
        + (" before the game began" if data.turn == 0 else f" in turn {data.turn}" if data.turn else "")
        + (" (only helped to finish)" if data.helped else "") + (" (recorded after the game)" if finished else ""),
        "game", game_id,
    )
    if finished:
        db.flush()
        _recalculate_ratings_for_game(db, game.game_type or "his")
    db.commit()
    db.refresh(game)
    return _game_out(game, db)


@router.patch("/{game_id}/substitutions/{sub_id}", response_model=schemas.GameOut)
def patch_substitution(
    game_id: int,
    sub_id: int,
    data: schemas.SubstitutionPatch,
    db: Session = Depends(get_db),
    moderator: models.User = Depends(auth_utils.require_admin),
):
    """Correct a recorded substitution: its turn (0 = before the game began, which
    changes who gets the rating) or whether the incoming player only helped to
    finish the table (then it does not count for them in the tournament)."""
    game = db.query(models.Game).filter(models.Game.id == game_id).first()
    sub = db.query(models.GameSubstitution).filter(
        models.GameSubstitution.id == sub_id, models.GameSubstitution.game_id == game_id).first()
    if not game or not sub:
        raise HTTPException(status_code=404, detail="Substitution not found")
    bits = []
    rating_changes = False
    if "turn" in data.model_fields_set and data.turn != sub.turn:
        rating_changes = (data.turn == 0) != (sub.turn == 0)
        bits.append(f"turn {sub.turn if sub.turn is not None else '—'} → {data.turn if data.turn is not None else '—'}")
        sub.turn = data.turn
    if data.helped is not None and data.helped != bool(sub.helped):
        bits.append("only helped to finish" if data.helped else "no longer marked as only helping to finish")
        sub.helped = data.helped
    if bits:
        in_user = db.get(models.User, sub.in_user_id)
        log_action(db, moderator, f"Substitution in game {_game_label(game)} ({sub.faction}, "
                   f"{in_user.display_name if in_user else sub.in_user_id}): " + "; ".join(bits), "game", game_id)
        if rating_changes and game.status == models.GameStatus.completed:
            db.flush()
            _recalculate_ratings_for_game(db, game.game_type or "his")
    db.commit()
    db.refresh(game)
    return _game_out(game, db)


@router.delete("/{game_id}/substitutions/{sub_id}", response_model=schemas.GameOut)
def remove_substitution(
    game_id: int,
    sub_id: int,
    db: Session = Depends(get_db),
    moderator: models.User = Depends(auth_utils.require_admin),
):
    """Remove the most-recent substitution for a game, restoring the previous player."""
    game = db.query(models.Game).filter(models.Game.id == game_id).first()
    if not game:
        raise HTTPException(status_code=404, detail="Game not found")

    sub = db.query(models.GameSubstitution).filter(
        models.GameSubstitution.id == sub_id,
        models.GameSubstitution.game_id == game_id,
    ).first()
    if not sub:
        raise HTTPException(status_code=404, detail="Substitution not found")

    # Only allow removing the latest substitution for this faction to keep history consistent
    latest = db.query(models.GameSubstitution).filter(
        models.GameSubstitution.game_id == game_id,
        models.GameSubstitution.faction == sub.faction,
    ).order_by(models.GameSubstitution.seq.desc()).first()
    if latest.id != sub_id:
        raise HTTPException(
            status_code=400,
            detail="Only the most recent substitution for a faction can be removed"
        )

    # Restore the out_user to the game_players row
    gp = db.query(models.GamePlayer).filter(
        models.GamePlayer.game_id == game_id,
        models.GamePlayer.faction == sub.faction,
    ).first()
    if gp:
        gp.user_id = sub.out_user_id

    log_action(
        db, moderator,
        f"Removed substitution #{sub.seq} in game {_game_label(game)} "
        f"({sub.faction}: restored player {sub.out_user_id})",
        "game", game_id,
    )
    db.delete(sub)
    if game.status == models.GameStatus.completed:
        db.flush()
        _recalculate_ratings_for_game(db, game.game_type or "his")
    db.commit()
    db.refresh(game)
    return _game_out(game, db)


@router.get("/{game_id}", response_model=schemas.GameOut)
def get_game(game_id: int, db: Session = Depends(get_db)):
    game = db.query(models.Game).filter(models.Game.id == game_id).first()
    if not game:
        raise HTTPException(status_code=404, detail="Game not found")
    return _game_out(game, db)

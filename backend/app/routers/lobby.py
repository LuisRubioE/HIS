import random
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session, selectinload
from typing import List, Optional

from ..database import get_db
from .. import models, schemas, auth as auth_utils
from ..models import GAME_FACTIONS, GAME_PLAYER_COUNT, GAME_ELO_ATTR
from ..audit import log_action

router = APIRouter(prefix="/api/lobby", tags=["lobby"])


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _table_out(
    table: models.LobbyTable,
    db: Session,
    users_by_id: Optional[dict] = None,
) -> schemas.LobbyTableOut:
    # users_by_id lets list callers pre-fetch every referenced user in one
    # query; single-table callers keep the per-id lookups.
    def _user(uid):
        if users_by_id is not None:
            return users_by_id.get(uid)
        return db.query(models.User).filter(models.User.id == uid).first()

    creator = _user(table.created_by_id)
    seats_out = []
    for s in table.seats:
        if s.status == "declined":
            continue
        u = _user(s.user_id)
        seats_out.append(schemas.LobbyTableSeatOut(
            user_id=s.user_id,
            user_name=u.display_name if u else "?",
            country=u.country if u else None,
            faction=s.faction,
            status=s.status,
        ))
    return schemas.LobbyTableOut(
        id=table.id,
        code=table.code,
        game_type=table.game_type,
        created_by_id=table.created_by_id,
        created_by_name=creator.display_name if creator else "?",
        status=table.status,
        min_karma=table.min_karma,
        min_rating=table.min_rating,
        description=table.description,
        created_at=table.created_at,
        started_at=table.started_at,
        total_seats=GAME_PLAYER_COUNT.get(table.game_type, 6),
        seats=seats_out,
        game_id=table.game_id,
    )


def _active_seat_count(table: models.LobbyTable) -> int:
    return sum(1 for s in table.seats if s.status in ("confirmed", "invited"))


def _try_start_game(table: models.LobbyTable, db: Session) -> None:
    """Start game if all seats are confirmed and table is full."""
    gt = table.game_type
    total = GAME_PLAYER_COUNT[gt]
    confirmed = [s for s in table.seats if s.status == "confirmed"]
    invited   = [s for s in table.seats if s.status == "invited"]

    if len(confirmed) != total or len(invited) > 0:
        return  # not ready yet

    # Assign factions to players who left theirs open
    taken    = {s.faction for s in confirmed if s.faction}
    all_facs = list(GAME_FACTIONS[gt])
    free     = [f for f in all_facs if f not in taken]
    random.shuffle(free)

    open_seats = [s for s in confirmed if not s.faction]
    for seat, faction in zip(open_seats, free):
        seat.faction = faction

    # Create the Game
    elo_attr = GAME_ELO_ATTR[gt]
    creator  = db.query(models.User).filter(models.User.id == table.created_by_id).first()
    game = models.Game(
        game_type=gt,
        created_by_id=table.created_by_id,
        status=models.GameStatus.in_progress,
        external_id=table.code,
    )
    db.add(game)
    db.flush()

    for seat in confirmed:
        user = db.query(models.User).filter(models.User.id == seat.user_id).first()
        db.add(models.GamePlayer(
            game_id=game.id,
            user_id=seat.user_id,
            faction=seat.faction,
            elo_before=getattr(user, elo_attr) if user else None,
        ))

    now = datetime.now(timezone.utc)
    table.status     = "started"
    table.game_id    = game.id
    table.started_at = now

    # Notify all players
    for seat in confirmed:
        db.add(models.Notification(
            user_id=seat.user_id,
            type="game_started",
            entity_type="game",
            entity_id=game.id,
            message=f"Your friendly game {table.code} ({gt.upper()}) has started! All players are ready.",
        ))

    log_action(db, creator, f"Lobby table {table.code} started — game #{game.id} created", "game", game.id)


def _notify_invite(table: models.LobbyTable, invited_user: models.User, db: Session) -> None:
    db.add(models.Notification(
        user_id=invited_user.id,
        type="table_invite",
        entity_type="lobby_table",
        entity_id=table.id,
        message=f"You've been invited to join lobby table {table.code} ({table.game_type.upper()}). Accept or decline in Find Game.",
    ))


def _player_meets_criteria(table: models.LobbyTable, user: models.User) -> bool:
    if table.min_karma is not None:
        if user.karma_score is None or user.karma_score < table.min_karma:
            return False
    if table.min_rating is not None:
        elo_attr = GAME_ELO_ATTR.get(table.game_type, "elo_rating")
        if getattr(user, elo_attr, 0) < table.min_rating:
            return False
    return True


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.get("/", response_model=schemas.LobbyListOut)
def list_lobby(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth_utils.get_current_user),
):
    # This endpoint is polled every 60 s by every visible session, so load
    # everything in a fixed number of queries: tables + seats via selectinload,
    # then every referenced user (creators + seat holders) in one batch that
    # _table_out reads instead of issuing one query per seat.
    all_open = (
        db.query(models.LobbyTable)
        .options(selectinload(models.LobbyTable.seats))
        .filter(models.LobbyTable.status == "open")
        .order_by(models.LobbyTable.created_at.desc())
        .all()
    )

    my_seat_table_ids = {
        table_id for (table_id,) in db.query(models.LobbyTableSeat.table_id).filter(
            models.LobbyTableSeat.user_id == current_user.id,
            models.LobbyTableSeat.status.in_(["confirmed", "invited"]),
        ).all()
    }

    user_ids = {t.created_by_id for t in all_open}
    for t in all_open:
        user_ids.update(s.user_id for s in t.seats)
    users_by_id = {
        u.id: u
        for u in db.query(models.User).filter(models.User.id.in_(user_ids)).all()
    } if user_ids else {}

    my_tables   = [t for t in all_open if t.id in my_seat_table_ids]
    available   = [
        t for t in all_open
        if t.id not in my_seat_table_ids
        and _active_seat_count(t) < GAME_PLAYER_COUNT.get(t.game_type, 6)
        and _player_meets_criteria(t, current_user)
    ]

    # Admins and moderators also see every other open table (full ones,
    # or ones whose karma/rating bar they don't clear) — read-only visibility,
    # plus the existing staff edit/cancel/invite controls.
    is_staff = current_user.role in (models.UserRole.admin, models.UserRole.moderator)
    staff_visible: list[models.LobbyTable] = []
    if is_staff:
        available_ids = {t.id for t in available}
        staff_visible = [
            t for t in all_open
            if t.id not in my_seat_table_ids and t.id not in available_ids
        ]

    return schemas.LobbyListOut(
        my_seats=[_table_out(t, db, users_by_id) for t in my_tables],
        available=[_table_out(t, db, users_by_id) for t in available],
        staff_visible=[_table_out(t, db, users_by_id) for t in staff_visible],
    )


@router.post("/", response_model=schemas.LobbyTableOut, status_code=201)
def create_table(
    data: schemas.LobbyTableCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth_utils.get_current_user),
):
    gt = data.game_type.value
    valid_factions = set(GAME_FACTIONS[gt])

    if data.faction and data.faction not in valid_factions:
        raise HTTPException(status_code=422, detail=f"Invalid faction for {gt.upper()}")

    if current_user.email.endswith("@no-email.his"):
        raise HTTPException(status_code=422, detail="Your account has no real email and cannot create lobby tables")

    total_seats = GAME_PLAYER_COUNT[gt]
    if len(data.invited_user_ids) >= total_seats:
        raise HTTPException(status_code=422, detail=f"Cannot invite {len(data.invited_user_ids)} players — game only has {total_seats} seats (including you)")

    # Find the lowest F-code not in use by any active (non-cancelled) table
    active_codes = {
        t.code for t in db.query(models.LobbyTable)
        .filter(models.LobbyTable.status != "cancelled")
        .all()
    }
    n = 1
    while True:
        candidate = f"F{n:03d}"
        if candidate not in active_codes:
            break
        n += 1

    # If a cancelled row still holds that code, remove it (and its seats) to free the unique slot
    stale = db.query(models.LobbyTable).filter(
        models.LobbyTable.code == candidate,
        models.LobbyTable.status == "cancelled",
    ).first()
    if stale:
        db.query(models.LobbyTableSeat).filter(
            models.LobbyTableSeat.table_id == stale.id
        ).delete(synchronize_session=False)
        db.delete(stale)
        db.flush()

    table = models.LobbyTable(
        code=candidate,
        game_type=gt,
        created_by_id=current_user.id,
        status="open",
        min_karma=data.min_karma,
        min_rating=data.min_rating,
        description=data.description,
    )
    db.add(table)
    db.flush()

    now = datetime.now(timezone.utc)

    # Creator seat (confirmed)
    db.add(models.LobbyTableSeat(
        table_id=table.id,
        user_id=current_user.id,
        faction=data.faction,
        status="confirmed",
        responded_at=now,
    ))

    # Invited seats
    seen_ids = {current_user.id}
    for uid in data.invited_user_ids:
        if uid in seen_ids:
            continue
        invited = db.query(models.User).filter(models.User.id == uid, models.User.is_active == True).first()
        if not invited:
            raise HTTPException(status_code=404, detail=f"User {uid} not found")
        seen_ids.add(uid)
        db.add(models.LobbyTableSeat(
            table_id=table.id,
            user_id=uid,
            faction=None,
            status="invited",
            invited_at=now,
        ))
        _notify_invite(table, invited, db)

    log_action(db, current_user, f"Created lobby table {table.code} ({gt.upper()})", "lobby_table", table.id)
    db.commit()
    db.refresh(table)
    return _table_out(table, db)


@router.post("/{table_id}/join", response_model=schemas.LobbyTableOut)
def join_table(
    table_id: int,
    data: schemas.LobbyJoinIn,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth_utils.get_current_user),
):
    # Lock the table row for the duration of the transaction so two players
    # can't both pass the "table full" / faction-free checks and over-fill it.
    table = (
        db.query(models.LobbyTable)
        .filter(models.LobbyTable.id == table_id)
        .with_for_update()
        .first()
    )
    if not table:
        raise HTTPException(status_code=404, detail="Table not found")
    if table.status != "open":
        raise HTTPException(status_code=400, detail="Table is not open")

    existing = db.query(models.LobbyTableSeat).filter(
        models.LobbyTableSeat.table_id == table_id,
        models.LobbyTableSeat.user_id == current_user.id,
    ).first()
    if existing and existing.status in ("confirmed", "invited"):
        raise HTTPException(status_code=400, detail="You already have a seat at this table")

    if not _player_meets_criteria(table, current_user):
        raise HTTPException(status_code=403, detail="You do not meet this table's requirements")

    if _active_seat_count(table) >= GAME_PLAYER_COUNT[table.game_type]:
        raise HTTPException(status_code=400, detail="Table is full")

    gt = table.game_type
    if data.faction:
        if data.faction not in GAME_FACTIONS[gt]:
            raise HTTPException(status_code=422, detail=f"Invalid faction for {gt.upper()}")
        taken = {s.faction for s in table.seats if s.status in ("confirmed", "invited") and s.faction}
        if data.faction in taken:
            raise HTTPException(status_code=400, detail=f"Faction '{data.faction}' is already taken")

    if existing:  # previously declined — reuse row
        existing.faction = data.faction
        existing.status = "confirmed"
        existing.responded_at = datetime.now(timezone.utc)
    else:
        db.add(models.LobbyTableSeat(
            table_id=table_id,
            user_id=current_user.id,
            faction=data.faction,
            status="confirmed",
            responded_at=datetime.now(timezone.utc),
        ))

    db.flush()
    db.refresh(table)
    _try_start_game(table, db)
    log_action(db, current_user, f"Joined lobby table {table.code}", "lobby_table", table.id)
    db.commit()
    db.refresh(table)
    return _table_out(table, db)


@router.post("/{table_id}/respond", response_model=schemas.LobbyTableOut)
def respond_to_invite(
    table_id: int,
    data: schemas.LobbyRespondIn,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth_utils.get_current_user),
):
    table = (
        db.query(models.LobbyTable)
        .filter(models.LobbyTable.id == table_id)
        .with_for_update()
        .first()
    )
    if not table:
        raise HTTPException(status_code=404, detail="Table not found")
    if table.status != "open":
        raise HTTPException(status_code=400, detail="Table is no longer open")

    seat = db.query(models.LobbyTableSeat).filter(
        models.LobbyTableSeat.table_id == table_id,
        models.LobbyTableSeat.user_id == current_user.id,
        models.LobbyTableSeat.status == "invited",
    ).first()
    if not seat:
        raise HTTPException(status_code=404, detail="No pending invitation for you at this table")

    now = datetime.now(timezone.utc)

    if data.accept:
        gt = table.game_type
        if data.faction:
            if data.faction not in GAME_FACTIONS[gt]:
                raise HTTPException(status_code=422, detail=f"Invalid faction for {gt.upper()}")
            taken = {s.faction for s in table.seats if s.status in ("confirmed", "invited") and s.faction and s.user_id != current_user.id}
            if data.faction in taken:
                raise HTTPException(status_code=400, detail=f"Faction '{data.faction}' is already taken")
            seat.faction = data.faction
        # If no faction chosen, keep the one assigned in the invite (seat.faction unchanged)
        seat.status       = "confirmed"
        seat.responded_at = now
        db.flush()
        db.refresh(table)
        _try_start_game(table, db)
        log_action(db, current_user, f"Accepted invitation to lobby table {table.code}", "lobby_table", table.id)
    else:
        seat.status       = "declined"
        seat.responded_at = now
        log_action(db, current_user, f"Declined invitation to lobby table {table.code}", "lobby_table", table.id)

    db.commit()
    db.refresh(table)
    return _table_out(table, db)


@router.delete("/{table_id}/leave", response_model=schemas.LobbyTableOut)
def leave_table(
    table_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth_utils.get_current_user),
):
    table = db.query(models.LobbyTable).filter(models.LobbyTable.id == table_id).first()
    if not table:
        raise HTTPException(status_code=404, detail="Table not found")
    if table.status != "open":
        raise HTTPException(status_code=400, detail="Table is no longer open")

    seat = db.query(models.LobbyTableSeat).filter(
        models.LobbyTableSeat.table_id == table_id,
        models.LobbyTableSeat.user_id == current_user.id,
        models.LobbyTableSeat.status == "confirmed",
    ).first()
    if not seat:
        raise HTTPException(status_code=404, detail="You do not have a confirmed seat at this table")

    db.delete(seat)
    db.flush()
    db.refresh(table)

    remaining = _active_seat_count(table)
    if remaining == 0:
        table.status = "cancelled"
        log_action(db, current_user, f"Left (and cancelled) lobby table {table.code}", "lobby_table", table.id)
    else:
        log_action(db, current_user, f"Left lobby table {table.code}", "lobby_table", table.id)

    db.commit()
    db.refresh(table)
    return _table_out(table, db)


@router.delete("/{table_id}/seats/{user_id}", response_model=schemas.LobbyTableOut)
def kick_invited_player(
    table_id: int,
    user_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth_utils.get_current_user),
):
    """A confirmed player (or admin) can remove an uninvited player who hasn't responded."""
    table = db.query(models.LobbyTable).filter(models.LobbyTable.id == table_id).first()
    if not table:
        raise HTTPException(status_code=404, detail="Table not found")
    if table.status != "open":
        raise HTTPException(status_code=400, detail="Table is no longer open")

    is_staff = current_user.role in (models.UserRole.admin, models.UserRole.moderator)
    caller_confirmed = any(
        s.user_id == current_user.id and s.status == "confirmed" for s in table.seats
    )
    if not caller_confirmed and not is_staff:
        raise HTTPException(status_code=403, detail="Only confirmed players at this table can remove invitees")

    if is_staff:
        # Staff can remove any seat (confirmed or invited)
        target = next((s for s in table.seats if s.user_id == user_id), None)
    else:
        # Regular confirmed players can only remove pending invitees
        target = next(
            (s for s in table.seats if s.user_id == user_id and s.status == "invited"), None
        )
    if not target:
        raise HTTPException(status_code=404, detail="Seat not found for that player")

    db.delete(target)
    db.flush()
    db.refresh(table)

    remaining = _active_seat_count(table)
    if remaining == 0:
        table.status = "cancelled"
        log_action(db, current_user, f"Removed player {user_id} from (and cancelled) lobby table {table.code}", "lobby_table", table.id)
    else:
        log_action(db, current_user, f"Removed player {user_id} from lobby table {table.code}", "lobby_table", table.id)

    db.commit()
    db.refresh(table)
    return _table_out(table, db)


@router.get("/{table_id}", response_model=schemas.LobbyTableOut)
def get_table(
    table_id: int,
    db: Session = Depends(get_db),
    _: models.User = Depends(auth_utils.get_current_user),
):
    table = db.query(models.LobbyTable).filter(models.LobbyTable.id == table_id).first()
    if not table:
        raise HTTPException(status_code=404, detail="Table not found")
    return _table_out(table, db)


@router.post("/{table_id}/cancel", response_model=schemas.LobbyTableOut)
def cancel_table(
    table_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth_utils.require_moderator_or_admin),
):
    """Admin or moderator can cancel any open lobby table."""
    table = db.query(models.LobbyTable).filter(models.LobbyTable.id == table_id).first()
    if not table:
        raise HTTPException(status_code=404, detail="Table not found")
    if table.status != "open":
        raise HTTPException(status_code=400, detail="Table is not open")
    table.status = "cancelled"
    log_action(db, current_user, f"Cancelled lobby table {table.code}", "lobby_table", table.id)
    db.commit()
    db.refresh(table)
    return _table_out(table, db)


@router.post("/{table_id}/invite", response_model=schemas.LobbyTableOut)
def invite_player(
    table_id: int,
    data: schemas.LobbyInviteIn,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth_utils.require_moderator_or_admin),
):
    """Admin or moderator can invite any player to an existing open table."""
    table = db.query(models.LobbyTable).filter(models.LobbyTable.id == table_id).first()
    if not table:
        raise HTTPException(status_code=404, detail="Table not found")
    if table.status != "open":
        raise HTTPException(status_code=400, detail="Table is not open")
    if _active_seat_count(table) >= GAME_PLAYER_COUNT[table.game_type]:
        raise HTTPException(status_code=400, detail="Table is full")

    invited_user = db.query(models.User).filter(
        models.User.id == data.user_id, models.User.is_active == True
    ).first()
    if not invited_user:
        raise HTTPException(status_code=404, detail="User not found")

    existing = db.query(models.LobbyTableSeat).filter(
        models.LobbyTableSeat.table_id == table_id,
        models.LobbyTableSeat.user_id == data.user_id,
    ).first()
    if existing and existing.status in ("confirmed", "invited"):
        raise HTTPException(status_code=400, detail="User already has a seat at this table")

    now = datetime.now(timezone.utc)
    if existing:  # previously declined — reuse row
        existing.status = "invited"
        existing.faction = None
        existing.invited_at = now
    else:
        db.add(models.LobbyTableSeat(
            table_id=table_id,
            user_id=data.user_id,
            faction=None,
            status="invited",
            invited_at=now,
        ))

    _notify_invite(table, invited_user, db)
    log_action(db, current_user, f"Invited {invited_user.display_name} to lobby table {table.code}", "lobby_table", table.id)
    db.commit()
    db.refresh(table)
    return _table_out(table, db)


@router.patch("/{table_id}", response_model=schemas.LobbyTableOut)
def edit_table(
    table_id: int,
    data: schemas.LobbyTableEdit,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth_utils.require_moderator_or_admin),
):
    """Admin or moderator can edit an open lobby table."""
    table = db.query(models.LobbyTable).filter(models.LobbyTable.id == table_id).first()
    if not table:
        raise HTTPException(status_code=404, detail="Table not found")
    if table.status != "open":
        raise HTTPException(status_code=400, detail="Table is not open")
    if "description" in data.model_fields_set:
        table.description = data.description or None
    if "min_karma" in data.model_fields_set:
        table.min_karma = data.min_karma
    if "min_rating" in data.model_fields_set:
        table.min_rating = data.min_rating
    log_action(db, current_user, f"Edited lobby table {table.code}", "lobby_table", table.id)
    db.commit()
    db.refresh(table)
    return _table_out(table, db)


@router.post("/cleanup-cancelled")
def cleanup_cancelled_tables(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth_utils.require_moderator_or_admin),
):
    """One-time cleanup: delete all cancelled lobby tables that never started a game,
    so future table creation naturally fills code gaps (F001, F005, F006, etc.)."""
    cancelled = (
        db.query(models.LobbyTable)
        .filter(
            models.LobbyTable.status == "cancelled",
            models.LobbyTable.game_id.is_(None),
        )
        .all()
    )
    count = len(cancelled)
    for table in cancelled:
        db.query(models.LobbyTableSeat).filter(
            models.LobbyTableSeat.table_id == table.id
        ).delete(synchronize_session=False)
        db.delete(table)
    db.commit()
    log_action(db, current_user, f"Cleaned up {count} cancelled lobby tables with no associated game", "lobby_table", None)
    return {"deleted": count}

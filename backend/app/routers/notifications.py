from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from typing import List

from ..database import get_db
from .. import models, schemas, auth as auth_utils

router = APIRouter(prefix="/api/notifications", tags=["notifications"])


def _karma_pending_count(user_id: int, db: Session) -> int:
    my_gps = (
        db.query(models.GamePlayer)
        .join(models.Game, models.Game.id == models.GamePlayer.game_id)
        .filter(
            models.GamePlayer.user_id  == user_id,
            models.Game.status         == models.GameStatus.completed,
            models.Game.karma_eligible == True,  # noqa: E712
        )
        .all()
    )
    count = 0
    for gp in my_gps:
        voted = db.query(models.KarmaVote).filter(
            models.KarmaVote.game_id  == gp.game_id,
            models.KarmaVote.voter_id == user_id,
        ).first()
        if not voted:
            count += 1
    return count


@router.get("/count", response_model=schemas.NotificationCountOut)
def notification_count(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth_utils.get_current_user),
):
    unread = db.query(models.Notification).filter(
        models.Notification.user_id == current_user.id,
        models.Notification.read    == False,  # noqa: E712
    ).count()
    karma = _karma_pending_count(current_user.id, db)
    return schemas.NotificationCountOut(
        total=unread + karma,
        karma_pending=karma,
        unread_notifications=unread,
    )


@router.get("/", response_model=List[schemas.NotificationOut])
def list_notifications(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth_utils.get_current_user),
):
    return db.query(models.Notification).filter(
        models.Notification.user_id == current_user.id,
    ).order_by(models.Notification.created_at.desc()).limit(50).all()


@router.put("/{notif_id}/read", response_model=schemas.NotificationOut)
def mark_read(
    notif_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth_utils.get_current_user),
):
    n = db.query(models.Notification).filter(
        models.Notification.id      == notif_id,
        models.Notification.user_id == current_user.id,
    ).first()
    if not n:
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail="Notification not found")
    n.read = True
    db.commit()
    return n


@router.put("/read-all", response_model=schemas.NotificationCountOut)
def mark_all_read(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth_utils.get_current_user),
):
    db.query(models.Notification).filter(
        models.Notification.user_id == current_user.id,
        models.Notification.read    == False,  # noqa: E712
    ).update({"read": True})
    db.commit()
    karma = _karma_pending_count(current_user.id, db)
    return schemas.NotificationCountOut(total=karma, karma_pending=karma, unread_notifications=0)

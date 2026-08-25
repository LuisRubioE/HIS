"""Achievements — public browsing + admin/moderator management & granting.

Phase 1 covers HIS only; the schema carries a `game_type` so VQ/TM can be added later.
Viewing (catalogue, who-earned-each, per-player list, images) is public.
Creating/editing/deleting the catalogue, uploading images and granting/revoking
awards require moderator or admin.
"""
from datetime import date
from typing import List

from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Query, Response
from sqlalchemy.orm import Session

from ..database import get_db
from .. import models, schemas, auth as auth_utils
from ..audit import log_action

router = APIRouter(prefix="/api/achievements", tags=["achievements"])

ALLOWED_IMAGE_TYPES = {
    "image/png": "image/png",
    "image/jpeg": "image/jpeg",
    "image/jpg": "image/jpeg",
    "image/webp": "image/webp",
    "image/gif": "image/gif",
}
MAX_IMAGE_BYTES = 2 * 1024 * 1024  # 2 MB


def _award_counts(db: Session, achievement_ids: List[int]) -> dict:
    if not achievement_ids:
        return {}
    from sqlalchemy import func as sa_func
    rows = (
        db.query(models.UserAchievement.achievement_id, sa_func.count(models.UserAchievement.id))
        .filter(models.UserAchievement.achievement_id.in_(achievement_ids))
        .group_by(models.UserAchievement.achievement_id)
        .all()
    )
    return {aid: cnt for aid, cnt in rows}


def _has_image(db: Session, achievement_id: int) -> bool:
    """SQL-side image flag — never pulls the deferred blob into memory."""
    return bool(
        db.query(models.Achievement.image_data.isnot(None))
        .filter(models.Achievement.id == achievement_id)
        .scalar()
    )


def _to_out(a: models.Achievement, award_count: int, has_image: bool) -> schemas.AchievementOut:
    # has_image is computed in SQL by callers; touching a.image_data here
    # would lazy-load the whole deferred blob.
    return schemas.AchievementOut(
        id=a.id,
        code=a.code,
        game_type=a.game_type,
        name=a.name,
        description=a.description,
        has_image=has_image,
        sort_order=a.sort_order,
        award_count=award_count,
    )


# ---------------------------------------------------------------------------
# Public reads
# ---------------------------------------------------------------------------
@router.get("/", response_model=List[schemas.AchievementOut])
def list_achievements(
    game: str = Query("his", description="Filter by game type: his, vq, tm"),
    db: Session = Depends(get_db),
):
    rows = (
        db.query(models.Achievement, models.Achievement.image_data.isnot(None))
        .filter(models.Achievement.game_type == game)
        .order_by(models.Achievement.sort_order, models.Achievement.code)
        .all()
    )
    counts = _award_counts(db, [a.id for a, _ in rows])
    return [_to_out(a, counts.get(a.id, 0), bool(img)) for a, img in rows]


@router.get("/by-user/{user_id}", response_model=List[schemas.UserAchievementEntry])
def list_user_achievements(user_id: int, db: Session = Depends(get_db)):
    rows = (
        db.query(models.UserAchievement)
        .filter(models.UserAchievement.user_id == user_id)
        .all()
    )
    if not rows:
        return []
    ach_map = {
        a.id: (a, bool(img))
        for a, img in db.query(models.Achievement, models.Achievement.image_data.isnot(None))
        .filter(models.Achievement.id.in_([r.achievement_id for r in rows])).all()
    }
    game_ids = [r.game_id for r in rows if r.game_id]
    games_map = {
        g.id: g for g in db.query(models.Game).filter(models.Game.id.in_(game_ids)).all()
    } if game_ids else {}

    out = []
    for r in rows:
        entry = ach_map.get(r.achievement_id)
        if not entry:
            continue
        a, a_has_image = entry
        g = games_map.get(r.game_id)
        out.append(schemas.UserAchievementEntry(
            achievement_id=a.id,
            code=a.code,
            name=a.name,
            description=a.description,
            game_type=a.game_type,
            has_image=a_has_image,
            game_id=r.game_id,
            game_external_id=g.external_id if g else None,
            awarded_date=r.awarded_date,
        ))
    out.sort(key=lambda e: (e.awarded_date or date.min), reverse=True)
    return out


@router.get("/{achievement_id}", response_model=schemas.AchievementDetailOut)
def get_achievement(achievement_id: int, db: Session = Depends(get_db)):
    a = db.query(models.Achievement).filter(models.Achievement.id == achievement_id).first()
    if not a:
        raise HTTPException(status_code=404, detail="Achievement not found")

    awards = (
        db.query(models.UserAchievement)
        .filter(models.UserAchievement.achievement_id == achievement_id)
        .all()
    )
    uids = {aw.user_id for aw in awards} | {aw.granted_by_id for aw in awards if aw.granted_by_id}
    users_map = {
        u.id: u for u in db.query(models.User).filter(models.User.id.in_(uids)).all()
    } if uids else {}
    game_ids = [aw.game_id for aw in awards if aw.game_id]
    games_map = {
        g.id: g for g in db.query(models.Game).filter(models.Game.id.in_(game_ids)).all()
    } if game_ids else {}

    award_out = []
    for aw in awards:
        u = users_map.get(aw.user_id)
        g = games_map.get(aw.game_id)
        gb = users_map.get(aw.granted_by_id)
        award_out.append(schemas.AchievementAwardOut(
            id=aw.id,
            user_id=aw.user_id,
            user_name=u.display_name if u else "?",
            country=u.country if u else None,
            game_id=aw.game_id,
            game_external_id=g.external_id if g else None,
            awarded_date=aw.awarded_date,
            granted_by_id=aw.granted_by_id,
            granted_by_name=gb.display_name if gb else None,
            created_at=aw.created_at,
        ))
    award_out.sort(key=lambda e: (e.awarded_date or date.min), reverse=True)

    detail = schemas.AchievementDetailOut(
        id=a.id, code=a.code, game_type=a.game_type, name=a.name,
        description=a.description, has_image=_has_image(db, a.id),
        sort_order=a.sort_order, award_count=len(award_out), awards=award_out,
    )
    return detail


@router.get("/{achievement_id}/image")
def get_achievement_image(achievement_id: int, db: Session = Depends(get_db)):
    a = db.query(models.Achievement).filter(models.Achievement.id == achievement_id).first()
    if not a or not a.image_data:
        raise HTTPException(status_code=404, detail="No image")
    return Response(
        content=a.image_data,
        media_type=a.image_mimetype or "image/png",
        headers={"Cache-Control": "public, max-age=86400"},
    )


# ---------------------------------------------------------------------------
# Catalogue management (moderator/admin)
# ---------------------------------------------------------------------------
@router.post("/", response_model=schemas.AchievementOut, status_code=201)
def create_achievement(
    data: schemas.AchievementCreate,
    db: Session = Depends(get_db),
    admin: models.User = Depends(auth_utils.require_moderator_or_admin),
):
    if data.game_type not in ("his", "vq", "tm"):
        raise HTTPException(status_code=400, detail="Invalid game_type")
    if db.query(models.Achievement).filter(models.Achievement.code == data.code).first():
        raise HTTPException(status_code=409, detail=f"Code '{data.code}' already exists")

    sort_order = data.sort_order
    if sort_order is None:
        from sqlalchemy import func as sa_func
        sort_order = (db.query(sa_func.max(models.Achievement.sort_order))
                      .filter(models.Achievement.game_type == data.game_type).scalar() or 0) + 1

    a = models.Achievement(
        code=data.code, name=data.name, game_type=data.game_type,
        description=data.description, sort_order=sort_order,
    )
    db.add(a)
    db.flush()
    log_action(db, admin, f"Created achievement {a.code} '{a.name}'", "achievement", a.id)
    db.commit()
    db.refresh(a)
    return _to_out(a, 0, has_image=False)


@router.patch("/{achievement_id}", response_model=schemas.AchievementOut)
def update_achievement(
    achievement_id: int,
    data: schemas.AchievementUpdate,
    db: Session = Depends(get_db),
    admin: models.User = Depends(auth_utils.require_moderator_or_admin),
):
    a = db.query(models.Achievement).filter(models.Achievement.id == achievement_id).first()
    if not a:
        raise HTTPException(status_code=404, detail="Achievement not found")

    if data.code is not None and data.code.strip() and data.code != a.code:
        if db.query(models.Achievement).filter(
            models.Achievement.code == data.code, models.Achievement.id != achievement_id
        ).first():
            raise HTTPException(status_code=409, detail=f"Code '{data.code}' already exists")
        a.code = data.code.strip()
    if data.name is not None and data.name.strip():
        a.name = data.name.strip()
    if data.game_type is not None:
        if data.game_type not in ("his", "vq", "tm"):
            raise HTTPException(status_code=400, detail="Invalid game_type")
        a.game_type = data.game_type
    if data.description is not None:
        a.description = data.description
    if data.sort_order is not None:
        a.sort_order = data.sort_order

    counts = _award_counts(db, [a.id])
    log_action(db, admin, f"Updated achievement {a.code}", "achievement", a.id)
    db.commit()
    db.refresh(a)
    return _to_out(a, counts.get(a.id, 0), _has_image(db, a.id))


@router.delete("/{achievement_id}", status_code=204)
def delete_achievement(
    achievement_id: int,
    db: Session = Depends(get_db),
    admin: models.User = Depends(auth_utils.require_moderator_or_admin),
):
    a = db.query(models.Achievement).filter(models.Achievement.id == achievement_id).first()
    if not a:
        raise HTTPException(status_code=404, detail="Achievement not found")
    code = a.code
    db.delete(a)   # cascade removes its awards
    log_action(db, admin, f"Deleted achievement {code}", "achievement", achievement_id)
    db.commit()
    return Response(status_code=204)


@router.post("/{achievement_id}/image", response_model=schemas.AchievementOut)
async def upload_achievement_image(
    achievement_id: int,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    admin: models.User = Depends(auth_utils.require_moderator_or_admin),
):
    a = db.query(models.Achievement).filter(models.Achievement.id == achievement_id).first()
    if not a:
        raise HTTPException(status_code=404, detail="Achievement not found")

    content_type = (file.content_type or "").lower()
    if content_type not in ALLOWED_IMAGE_TYPES:
        raise HTTPException(status_code=400, detail="Image must be PNG, JPG, WebP or GIF")

    data = await file.read()
    if not data:
        raise HTTPException(status_code=400, detail="Empty file")
    if len(data) > MAX_IMAGE_BYTES:
        raise HTTPException(status_code=400, detail="Image must be 2 MB or smaller")

    a.image_data = data
    a.image_mimetype = ALLOWED_IMAGE_TYPES[content_type]
    counts = _award_counts(db, [a.id])
    log_action(db, admin, f"Uploaded image for achievement {a.code}", "achievement", a.id)
    db.commit()
    db.refresh(a)
    return _to_out(a, counts.get(a.id, 0), has_image=True)


# ---------------------------------------------------------------------------
# Granting / revoking (moderator/admin)
# ---------------------------------------------------------------------------
@router.post("/{achievement_id}/awards", response_model=schemas.AchievementAwardOut, status_code=201)
def grant_achievement(
    achievement_id: int,
    data: schemas.AchievementGrantIn,
    db: Session = Depends(get_db),
    admin: models.User = Depends(auth_utils.require_moderator_or_admin),
):
    a = db.query(models.Achievement).filter(models.Achievement.id == achievement_id).first()
    if not a:
        raise HTTPException(status_code=404, detail="Achievement not found")

    user = db.query(models.User).filter(models.User.id == data.user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="Player not found")

    game = db.query(models.Game).filter(models.Game.id == data.game_id).first()
    if not game:
        raise HTTPException(status_code=404, detail="Table (game) not found")
    if game.game_type != a.game_type:
        raise HTTPException(
            status_code=400,
            detail=f"Table is a {game.game_type.upper()} game but the achievement is for {a.game_type.upper()}",
        )

    played = db.query(models.GamePlayer).filter(
        models.GamePlayer.game_id == data.game_id,
        models.GamePlayer.user_id == data.user_id,
    ).first()
    if not played:
        raise HTTPException(status_code=400, detail="That player did not play at the selected table")

    if db.query(models.UserAchievement).filter(
        models.UserAchievement.achievement_id == achievement_id,
        models.UserAchievement.user_id == data.user_id,
    ).first():
        raise HTTPException(status_code=409, detail=f"{user.display_name} already has this achievement")

    awarded_date = data.awarded_date
    if awarded_date is None:
        ref = game.completed_at or game.created_at
        awarded_date = ref.date() if ref else None

    award = models.UserAchievement(
        achievement_id=achievement_id,
        user_id=data.user_id,
        game_id=data.game_id,
        awarded_date=awarded_date,
        granted_by_id=admin.id,
    )
    db.add(award)
    db.flush()
    log_action(
        db, admin,
        f"Granted achievement {a.code} '{a.name}' to {user.display_name}",
        "achievement", a.id,
    )
    db.commit()
    db.refresh(award)
    return schemas.AchievementAwardOut(
        id=award.id,
        user_id=user.id,
        user_name=user.display_name,
        country=user.country,
        game_id=game.id,
        game_external_id=game.external_id,
        awarded_date=award.awarded_date,
        granted_by_id=admin.id,
        granted_by_name=admin.display_name,
        created_at=award.created_at,
    )


@router.delete("/awards/{award_id}", status_code=204)
def revoke_achievement(
    award_id: int,
    db: Session = Depends(get_db),
    admin: models.User = Depends(auth_utils.require_moderator_or_admin),
):
    award = db.query(models.UserAchievement).filter(models.UserAchievement.id == award_id).first()
    if not award:
        raise HTTPException(status_code=404, detail="Award not found")
    ach = db.query(models.Achievement).filter(models.Achievement.id == award.achievement_id).first()
    user = db.query(models.User).filter(models.User.id == award.user_id).first()
    db.delete(award)
    log_action(
        db, admin,
        f"Revoked achievement {ach.code if ach else '?'} from {user.display_name if user else '?'}",
        "achievement", award.achievement_id,
    )
    db.commit()
    return Response(status_code=204)

"""Colony and caravan routes for CASTLE (TM games only).

Manages the TM colony board: 24 ocean colonies (naval resources) grouped
in 8 oceans, plus 3 caravan slots (Muslim-only). Each colony can be owned
by a major power (or none), and when owned, holds 0-1 hidden resource
visible only to the owner and the moderator.
"""
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session, joinedload

from ...database import get_db
from ... import models as his_models
from ..auth import get_castle_user
from .. import models as castle_models, deck_engine

router = APIRouter(prefix="/api/castle/games/{game_id}/tm/colonies", tags=["castle-colonies"])


# ── Schemas ──────────────────────────────────────────────────────────────────

class ColonyOut(BaseModel):
    name: str
    display_name: str
    colony_type: str  # naval | caravan
    ocean: Optional[str] = None
    ocean_label: Optional[str] = None
    owner: str  # faction or "none"
    has_resource: bool
    resource_card_name: Optional[str] = None
    resource_card_natural_id: Optional[str] = None
    resource_card_instance_id: Optional[int] = None
    resource_ops_value: Optional[int] = None


class SetOwnerIn(BaseModel):
    owner: str = Field(..., min_length=1, max_length=20)


class SendToTargetIn(BaseModel):
    target_faction: str = Field(..., min_length=1, max_length=20)
    container: Optional[int] = None


# ── Helpers ──────────────────────────────────────────────────────────────────

_DISPLAY_NAMES = {
    "cape_verde": "Cape Verde", "elmina": "Elmina", "guinea": "Guinea",
    "sao_tome": "São Tomé", "congo": "Congo", "luanda": "Luanda",
    "angola": "Angola", "cape_town": "Cape Town", "ascension": "Ascensión",
    "mozambique": "Mozambique", "madagascar": "Madagascar", "mombasa": "Mombasa",
    "goa": "Goa", "hormuz": "Hormuz", "colombo": "Colombo",
    "macao": "Macao", "timor": "Timor", "malacca": "Malacca",
    "cuba": "Cuba", "hispaniola": "Hispaniola", "panama": "Panama",
    "porto_seguro": "Porto Seguro", "salvador_bahia": "Salvador de Bahia",
    "cumana": "Cumaná",
    "marrakech": "Marrakech", "fez": "Fez", "tlemcen": "Tlemcen",
}

_VALID_OWNERS = {"muslim", "portugal", "spain", "france", "none"}


def _get_game(db: Session, game_id: int) -> castle_models.CastleGame:
    g = db.query(castle_models.CastleGame).filter(castle_models.CastleGame.id == game_id).first()
    if not g:
        raise HTTPException(404, "Game not found")
    if g.game_type_code != "tm":
        raise HTTPException(400, "Colonies are only available in TM games")
    return g


def _player_for_faction(
    db: Session, game: castle_models.CastleGame, faction: str,
) -> Optional[castle_models.CastleGamePlayer]:
    return db.query(castle_models.CastleGamePlayer).filter(
        castle_models.CastleGamePlayer.game_id == game.id,
        castle_models.CastleGamePlayer.faction == faction,
        castle_models.CastleGamePlayer.status == "confirmed",
    ).first()


def _is_mod_or_admin(game: castle_models.CastleGame, user: his_models.User) -> bool:
    # the moderator's seat only: a site admin has no moderator powers in a game (he may be playing it)
    return any(p.user_id == user.id and p.faction == "moderator" for p in game.players)


def _acting_faction(db: Session, game, user, faction: Optional[str]) -> Optional[str]:
    """The faction this request acts for: the one named, if the caller plays
    it or moderates (castle/acting.py); else the caller's own seat."""
    if faction:
        from .. import acting
        if acting.seat_for(db, game, user.id, faction) is None:
            raise HTTPException(403, "You do not play that faction")
        return faction
    return next((p.faction for p in game.players
                 if p.user_id == user.id and p.faction and p.faction != "moderator"), None)


def _assert_colony_owner(
    game: castle_models.CastleGame, user: his_models.User,
    col: dict, faction: Optional[str] = None,
) -> None:
    """Raise 403 unless the user controls the colony's owner faction or is mod."""
    if _is_mod_or_admin(game, user):
        return
    owner = col.get("owner", "none")
    if owner == "none":
        raise HTTPException(403, "Colony has no owner")
    user_factions = {p.faction for p in game.players if p.user_id == user.id and p.faction}
    if faction and faction in user_factions and faction == owner:
        return
    if owner in user_factions:
        return
    raise HTTPException(403, "Only the colony owner can perform this action")


def _colonies_out(
    game: castle_models.CastleGame, db: Session,
    viewer_faction: Optional[str], is_mod: bool,
) -> List[ColonyOut]:
    """Build the colony list with conditional resource visibility."""
    gv = game.game_variables or {}
    colonies_data = gv.get("colonies", {})
    result = []
    resource_ids = [c["resource_id"] for c in colonies_data.values() if c.get("resource_id")]
    card_map = {}
    if resource_ids:
        insts = (
            db.query(castle_models.CastleGameCardInstance)
            .options(joinedload(castle_models.CastleGameCardInstance.card))
            .filter(castle_models.CastleGameCardInstance.id.in_(resource_ids))
            .all()
        )
        card_map = {i.id: i for i in insts}

    for name, col in colonies_data.items():
        owner = col.get("owner", "none")
        rid = col.get("resource_id")
        inst = card_map.get(rid) if rid else None
        has_resource = inst is not None and inst.state == "on_colony"
        can_see = is_mod or (viewer_faction and viewer_faction == owner)
        result.append(ColonyOut(
            name=name,
            display_name=_DISPLAY_NAMES.get(name, name.replace("_", " ").title()),
            colony_type=col.get("type", "naval"),
            ocean=col.get("ocean"),
            ocean_label=deck_engine.TM_OCEAN_NAMES.get(col.get("ocean", ""), None),
            owner=owner,
            has_resource=has_resource,
            resource_card_name=inst.card.name if (has_resource and can_see) else None,
            resource_card_natural_id=inst.card.card_natural_id if (has_resource and can_see) else None,
            resource_card_instance_id=inst.id if (has_resource and can_see) else None,
            resource_ops_value=inst.card.ops_value if (has_resource and can_see) else None,
        ))
    return result


# ── Endpoints ────────────────────────────────────────────────────────────────

@router.get("", response_model=List[ColonyOut])
def get_colonies(
    game_id: int,
    faction: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    game = _get_game(db, game_id)
    # Self-heal: if game was created before colonies were added, seed them now.
    gv = game.game_variables or {}
    if "colonies" not in gv:
        deck_engine._tm_init_colonies(game)
        db.flush()
        turn = game.current_turn or 1
        deck_engine._tm_refill_colonies(db, game, turn, current_user.id, current_user.display_name)
        db.commit()
        db.refresh(game)
    # Self-heal for the T3→T4 Tlemcen bug: earlier _advance_turn wrote the
    # owner change to game_variables without flag_modified(), so a game that
    # crossed that boundary before the fix landed still shows Tlemcen with
    # owner=none in T4+. Fix it in-place on the next read.
    if (game.game_type_code == "tm"
            and (game.current_turn or 1) >= 4):
        gv2 = game.game_variables or {}
        cols = dict(gv2.get("colonies") or {})
        tlem = dict(cols.get("tlemcen") or {})
        if tlem.get("owner") in (None, "", "none"):
            from sqlalchemy.orm.attributes import flag_modified
            old_owner = tlem.get("owner") or "none"
            tlem["owner"] = "muslim"
            cols["tlemcen"] = tlem
            gv2 = dict(gv2)
            gv2["colonies"] = cols
            game.game_variables = gv2
            flag_modified(game, "game_variables")
            db.flush()
            deck_engine._log(
                db, game.id, game.current_turn or 1,
                current_user.id, current_user.display_name,
                "colony_owner_changed",
                {"colony": "tlemcen", "old_owner": old_owner,
                 "new_owner": "muslim", "actor_faction": "system",
                 "reason": "t3_to_t4_self_heal"},
            )
            db.commit()
            db.refresh(game)
    # ?faction= names whose resources to show: only a faction the caller plays
    # (or any, for the moderator's seat); else the caller's own seat. A player
    # could name a rival's faction and read its hidden resources before (15 Dec 2026).
    from .. import acting
    if faction and faction != "moderator" and acting.seat_of(game, current_user.id, faction) is None:
        faction = None
    viewer_faction = faction or next(
        (p.faction for p in game.players
         if p.user_id == current_user.id and p.faction and p.faction != "moderator"),
        None,
    )
    # Only apply mod visibility when actively viewing as moderator.
    acting_as_mod = _is_mod_or_admin(game, current_user) and (
        viewer_faction == "moderator" or viewer_faction is None
    )
    return _colonies_out(game, db, viewer_faction, acting_as_mod)


@router.get("/faces")
def get_resource_faces(
    game_id: int,
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """The resources as the map and the Power Boards draw them (the moderator,
    15 Dec 2026): each player sees face up only his own, those on his
    settlements and caravans and those in his Warehouse; the others face down.
    The moderator and the observers see them all face down (his correction
    tools, in the Settlements & Caravans panel, still name them).
    settlements: {colony: {deck_type, name, natural_id}}, the caller's only.
    warehouses: {faction: [{deck_type, hidden, name?, natural_id?}]}, every player's.
    naos: {nao: [{deck_type, hidden, name?, natural_id?}]}, the loot each Nao carries."""
    game = _get_game(db, game_id)
    mine = {p.faction for p in game.players
            if p.user_id == current_user.id and p.status == "confirmed"
            and p.faction in deck_engine._TM_PLAYERS}
    gv = game.game_variables or {}
    cols = gv.get("colonies") or {}
    ids = {c.get("resource_id"): name for name, c in cols.items()
           if isinstance(c, dict) and c.get("resource_id") and c.get("owner") in mine}
    settlements = {}
    if ids:
        insts = (db.query(castle_models.CastleGameCardInstance)
                 .options(joinedload(castle_models.CastleGameCardInstance.card))
                 .filter(castle_models.CastleGameCardInstance.id.in_(list(ids))).all())
        for i in insts:
            if i.state == "on_colony":
                settlements[ids[i.id]] = {"deck_type": i.deck_type, "name": i.card.name,
                                          "natural_id": i.card.card_natural_id}
    warehouses = {}
    for fac, rows in deck_engine._tm_hand_resources(db, game).items():
        warehouses[fac] = [({"deck_type": r.deck_type, "hidden": False, "name": r.card.name,
                             "natural_id": r.card.card_natural_id} if fac in mine
                            else {"deck_type": r.deck_type, "hidden": True})
                           for r in sorted(rows, key=lambda r: (r.deck_type, r.id if fac in mine else 0))]
    # the loot each Nao carries (18.6, ocean piracy): drawn on the Nao, so it
    # travels with it (the moderator, 17 Dec 2026); face up for its player only
    naos = {}
    from ..games.tm import ocean_piracy as OP
    loot = gv.get(OP.LOOT_KEY) or {}
    by_faction = {p.faction: p.id for p in game.players if p.faction}
    for nid, c in loot.items():
        if not c or OP.nao_marker(gv, nid) is None:
            continue
        fac = OP.nao_player(nid, gv)
        pid = by_faction.get(fac)
        if pid is None:
            continue
        rows = (db.query(castle_models.CastleGameCardInstance)
                .options(joinedload(castle_models.CastleGameCardInstance.card))
                .filter(castle_models.CastleGameCardInstance.game_id == game.id,
                        castle_models.CastleGameCardInstance.state == "stored_loot",
                        castle_models.CastleGameCardInstance.held_by_player_id == pid,
                        castle_models.CastleGameCardInstance.loot_container == int(c))
                .order_by(castle_models.CastleGameCardInstance.id).all())
        if rows:
            naos[nid] = [({"deck_type": r.deck_type, "hidden": False, "name": r.card.name,
                           "natural_id": r.card.card_natural_id} if fac in mine
                          else {"deck_type": r.deck_type, "hidden": True}) for r in rows]
    return {"settlements": settlements, "warehouses": warehouses, "naos": naos}


@router.post("/{colony}/owner")
def set_colony_owner(
    game_id: int, colony: str,
    data: SetOwnerIn,
    faction: Optional[str] = Query(None, description="The seat the caller is acting from (moderator / muslim / …). Used to attribute the log entry correctly when the same user holds several roles."),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    game = _get_game(db, game_id)
    from .. import acting as _acting
    _acting.tm_manual_only_moderator(game, current_user.id, "change the settlements")
    # Any player in this game (a seat) may reassign colony ownership.
    if not any(
        p.user_id == current_user.id for p in game.players
    ):
        raise HTTPException(403, "You are not a player in this game")
    from ..acting import is_moderator
    if game.game_type_code == "tm" and not is_moderator(game, current_user.id):
        # Step 3: a settlement is founded, taken or lost through the game's actions;
        # by hand, only the moderator corrects its owner
        raise HTTPException(403, "In Tanto Monta a settlement changes hands through the game's actions; "
                                 "ask the moderator for a correction")
    owner = data.owner.strip().lower()
    if owner not in _VALID_OWNERS:
        raise HTTPException(400, f"owner must be one of {sorted(_VALID_OWNERS)}")
    try:
        col = deck_engine.tm_set_colony_owner(
            db, game, colony, owner,
            current_user.id, current_user.display_name,
            acting_faction=faction,
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    db.commit()
    return {"ok": True, "colony": colony, "owner": owner}


@router.post("/{colony}/refill")
def refill_colony(
    game_id: int, colony: str,
    faction: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    game = _get_game(db, game_id)
    from .. import acting as _acting
    _acting.tm_manual_only_moderator(game, current_user.id, "change the settlements")
    gv = game.game_variables or {}
    colonies = gv.get("colonies", {})
    col = colonies.get(colony)
    if not col:
        raise HTTPException(404, "Colony not found")
    if col.get("owner", "none") == "none":
        raise HTTPException(400, "Colony has no owner")
    if col.get("resource_id") is not None:
        raise HTTPException(400, "Colony already has a resource")
    # Only the colony owner (or moderator) can refill.
    _assert_colony_owner(game, current_user, col, faction)
    turn = game.current_turn or 1
    inst = deck_engine._tm_refill_single_colony(
        db, game, colony, col, turn,
        current_user.id, current_user.display_name,
        acting_faction=faction,
    )
    if not inst:
        raise HTTPException(400, "No resources available in the deck")
    db.commit()
    return {"ok": True, "colony": colony}


@router.post("/{colony}/take-to-hand")
def take_colony_to_hand(
    game_id: int, colony: str,
    faction: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    game = _get_game(db, game_id)
    from .. import acting as _acting
    _acting.tm_manual_only_moderator(game, current_user.id, "change the settlements")
    gv = game.game_variables or {}
    col = gv.get("colonies", {}).get(colony)
    if not col:
        raise HTTPException(404, "Colony not found")
    _assert_colony_owner(game, current_user, col, faction)
    owner = col.get("owner", "none")
    player = _player_for_faction(db, game, faction or owner)
    if not player:
        raise HTTPException(400, "Owner faction not found")
    try:
        deck_engine._tm_colony_take_resource(
            db, game, colony, "in_hand", player,
            current_user.id, current_user.display_name,
            action_type="colony_take_to_hand",
            acting_faction=faction,
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    db.commit()
    return {"ok": True}


@router.post("/{colony}/discard")
def discard_colony_resource(
    game_id: int, colony: str,
    faction: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    game = _get_game(db, game_id)
    from .. import acting as _acting
    _acting.tm_manual_only_moderator(game, current_user.id, "change the settlements")
    gv = game.game_variables or {}
    col = gv.get("colonies", {}).get(colony)
    if not col:
        raise HTTPException(404, "Colony not found")
    _assert_colony_owner(game, current_user, col, faction)
    try:
        deck_engine._tm_colony_take_resource(
            db, game, colony, "discarded", None,
            current_user.id, current_user.display_name,
            action_type="colony_discard",
            acting_faction=faction,
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    db.commit()
    return {"ok": True}


@router.post("/{colony}/send-to-loot")
def send_colony_to_loot(
    game_id: int, colony: str,
    data: SendToTargetIn,
    faction: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    game = _get_game(db, game_id)
    from .. import acting as _acting
    _acting.tm_manual_only_moderator(game, current_user.id, "change the settlements")
    gv = game.game_variables or {}
    col = gv.get("colonies", {}).get(colony)
    if not col:
        raise HTTPException(404, "Colony not found")
    _assert_colony_owner(game, current_user, col, faction)
    if col.get("type") == "caravan":
        raise HTTPException(400, "Caravans do not use loot — use send-to-hand instead")
    target = _player_for_faction(db, game, data.target_faction.strip().lower())
    if not target:
        raise HTTPException(400, f"Faction '{data.target_faction}' not found")
    try:
        deck_engine._tm_colony_take_resource(
            db, game, colony, "stored_loot", target,
            current_user.id, current_user.display_name,
            action_type="colony_send_to_loot",
            container=data.container,
            acting_faction=faction,
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    db.commit()
    return {"ok": True}


@router.post("/{colony}/send-to-hand")
def send_colony_to_player_hand(
    game_id: int, colony: str,
    data: SendToTargetIn,
    faction: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """Caravan-only: send the resource to any player's hand."""
    game = _get_game(db, game_id)
    from .. import acting as _acting
    _acting.tm_manual_only_moderator(game, current_user.id, "change the settlements")
    gv = game.game_variables or {}
    col = gv.get("colonies", {}).get(colony)
    if not col:
        raise HTTPException(404, "Colony not found")
    _assert_colony_owner(game, current_user, col, faction)
    if col.get("type") != "caravan":
        raise HTTPException(400, "send-to-hand is only for caravans — use take-to-hand for colonies")
    target = _player_for_faction(db, game, data.target_faction.strip().lower())
    if not target:
        raise HTTPException(400, f"Faction '{data.target_faction}' not found")
    try:
        deck_engine._tm_colony_take_resource(
            db, game, colony, "in_hand", target,
            current_user.id, current_user.display_name,
            action_type="caravan_send_to_hand",
            acting_faction=faction,
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    db.commit()
    return {"ok": True}


# ── Ocean-level random actions ───────────────────────────────────────────────

@router.post("/ocean/{ocean}/random-to-hand")
def ocean_random_to_hand(
    game_id: int, ocean: str,
    faction: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    game = _get_game(db, game_id)
    from .. import acting as _acting
    _acting.tm_manual_only_moderator(game, current_user.id, "change the settlements")
    fac = _acting_faction(db, game, current_user, faction)
    player = _player_for_faction(db, game, fac) if fac else None
    if not player:
        raise HTTPException(403, "Player not found")
    try:
        deck_engine._tm_ocean_random_action(
            db, game, ocean, fac, "in_hand", player,
            current_user.id, current_user.display_name,
            action_type="ocean_random_to_hand",
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    db.commit()
    return {"ok": True}


@router.post("/ocean/{ocean}/random-discard")
def ocean_random_discard(
    game_id: int, ocean: str,
    faction: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    game = _get_game(db, game_id)
    from .. import acting as _acting
    _acting.tm_manual_only_moderator(game, current_user.id, "change the settlements")
    fac = _acting_faction(db, game, current_user, faction)
    if not fac:
        raise HTTPException(403, "Player not found")
    try:
        deck_engine._tm_ocean_random_action(
            db, game, ocean, fac, "discarded", None,
            current_user.id, current_user.display_name,
            action_type="ocean_random_discard",
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    db.commit()
    return {"ok": True}


@router.post("/ocean/{ocean}/random-to-loot")
def ocean_random_to_loot(
    game_id: int, ocean: str,
    data: SendToTargetIn,
    faction: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    game = _get_game(db, game_id)
    from .. import acting as _acting
    _acting.tm_manual_only_moderator(game, current_user.id, "change the settlements")
    fac = _acting_faction(db, game, current_user, faction)
    if not fac:
        raise HTTPException(403, "Player not found")
    target = _player_for_faction(db, game, data.target_faction.strip().lower())
    if not target:
        raise HTTPException(400, f"Faction '{data.target_faction}' not found")
    try:
        deck_engine._tm_ocean_random_action(
            db, game, ocean, fac, "stored_loot", target,
            current_user.id, current_user.display_name,
            action_type="ocean_random_to_loot",
            container=data.container,
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    db.commit()
    return {"ok": True}

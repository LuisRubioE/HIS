from pydantic import BaseModel
from typing import Optional, List, Any, Dict
from datetime import datetime


class CastleGamePlayerOut(BaseModel):
    id: int
    user_id: int
    faction: Optional[str] = None
    seat_order: Optional[int] = None
    status: str
    current_vp: int
    cards_next_turn: int

    model_config = {"from_attributes": True}


class CastleGameOut(BaseModel):
    id: int
    game_type_code: str
    name: str
    status: str
    created_by_id: int
    current_turn: int
    max_turns: Optional[int] = None
    created_at: datetime
    players: List[CastleGamePlayerOut] = []

    model_config = {"from_attributes": True}


class CastleGameCreate(BaseModel):
    game_type_code: str
    name: str
    max_turns: Optional[int] = None
    # user IDs to invite (excluding the creator, who is auto-confirmed)
    player_ids: List[int] = []
    # optional faction assignments: {user_id: faction_name}
    factions: Optional[Dict[int, str]] = None


class CastleActionLogOut(BaseModel):
    id: int
    game_id: int
    turn_number: int
    user_id: Optional[int] = None
    user_name: str
    action_type: str
    card_instance_id: Optional[int] = None
    action_data: Dict[str, Any] = {}
    sequence_number: int
    created_at: datetime

    model_config = {"from_attributes": True}


class CastleActionCreate(BaseModel):
    action_type: str
    action_data: Dict[str, Any] = {}
    card_instance_id: Optional[int] = None


class CastleMeOut(BaseModel):
    id: int
    email: str
    display_name: str
    role: str

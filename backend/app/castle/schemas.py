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
    passed_current_turn: bool = False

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
    player_ids: List[int] = []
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


# ── Phase 3: Cards ────────────────────────────────────────────────────────────

class CastleCardOut(BaseModel):
    id: int
    game_type_code: str
    card_natural_id: str
    name: str
    description: Optional[str] = None
    deck_type: str
    ops_value: int
    ops_value_headline: Optional[int] = None
    is_home_card: bool
    home_card_faction: Optional[str] = None
    home_card_condition: Optional[str] = None
    available_from_turn: int
    available_condition: Optional[str] = None
    after_event_action: str
    mandatory_event: bool

    model_config = {"from_attributes": True}


class CastleCardInstanceOut(BaseModel):
    id: int
    game_id: int
    card_id: int
    deck_type: str
    state: str
    held_by_player_id: Optional[int] = None
    turn_entered: int
    card: CastleCardOut

    model_config = {"from_attributes": True}


class CastleDeckStateOut(BaseModel):
    deck_type: str
    in_deck: int
    in_hand: int
    discarded: int
    removed: int
    in_play: int


class CastleDrawRequest(BaseModel):
    deck_type: str = "main"


class CastlePlayCardRequest(BaseModel):
    play_type: str          # 'event' | 'ops'
    notes: Optional[str] = None


class CastleImportResult(BaseModel):
    added: int
    updated: int
    errors: List[str]

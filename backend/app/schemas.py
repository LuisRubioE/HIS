from pydantic import BaseModel, EmailStr, field_validator, computed_field
from typing import Optional, List
from datetime import datetime
from .models import UserRole, GameStatus, TournamentStatus, Faction


# --- Auth ---

class UserLogin(BaseModel):
    email: EmailStr
    password: str


class Token(BaseModel):
    access_token: str
    token_type: str


class ForgotPassword(BaseModel):
    email: EmailStr


class ResetPassword(BaseModel):
    token: str
    new_password: str

    @field_validator("new_password")
    @classmethod
    def password_valid(cls, v: str) -> str:
        if len(v) < 6:
            raise ValueError("Password must be at least 6 characters")
        return v


# --- User ---

class UserCreate(BaseModel):
    first_name: str
    last_name: str
    email: EmailStr
    password: str
    phone: Optional[str] = None
    country: Optional[str] = None
    role: UserRole = UserRole.player

    @field_validator("first_name", "last_name")
    @classmethod
    def name_valid(cls, v: str) -> str:
        v = v.strip()
        if len(v) < 1:
            raise ValueError("This field is required")
        if len(v) > 50:
            raise ValueError("Cannot exceed 50 characters")
        return v

    @field_validator("password")
    @classmethod
    def password_valid(cls, v: str) -> str:
        if len(v) < 6:
            raise ValueError("Password must be at least 6 characters")
        return v

    @field_validator("country")
    @classmethod
    def country_valid(cls, v: Optional[str]) -> Optional[str]:
        if v and (len(v) < 2 or len(v) > 10):
            raise ValueError("Country code must be between 2 and 10 characters")
        return v.upper() if v else v


class UserUpdate(BaseModel):
    first_name: Optional[str] = None
    last_name: Optional[str] = None
    email: Optional[EmailStr] = None
    phone: Optional[str] = None
    country: Optional[str] = None
    role: Optional[UserRole] = None
    is_active: Optional[bool] = None
    password: Optional[str] = None  # if provided, changes password

    @field_validator("password")
    @classmethod
    def password_valid(cls, v: Optional[str]) -> Optional[str]:
        if v is not None and len(v) < 6:
            raise ValueError("Password must be at least 6 characters")
        return v

    @field_validator("country")
    @classmethod
    def country_valid(cls, v: Optional[str]) -> Optional[str]:
        if v and (len(v) < 2 or len(v) > 10):
            raise ValueError("Country code must be between 2 and 10 characters")
        return v.upper() if v else v


class UserPublic(BaseModel):
    id: int
    first_name: str
    last_name: str
    email: str
    phone: Optional[str]
    country: Optional[str]
    role: UserRole
    elo_rating: float
    games_played: int
    games_won: int
    is_active: bool
    created_at: datetime

    @computed_field
    @property
    def display_name(self) -> str:
        return f"{self.first_name} {self.last_name}".strip()

    model_config = {"from_attributes": True}


class UserSummary(BaseModel):
    id: int
    first_name: str
    last_name: str
    email: str
    country: Optional[str]
    elo_rating: float
    games_played: int
    games_won: int

    @computed_field
    @property
    def display_name(self) -> str:
        return f"{self.first_name} {self.last_name}".strip()

    model_config = {"from_attributes": True}


# --- Game ---

class GamePlayerIn(BaseModel):
    user_id: int
    faction: Faction


class GameCreate(BaseModel):
    players: List[GamePlayerIn]
    tournament_id: Optional[int] = None
    notes: Optional[str] = None

    @field_validator("players")
    @classmethod
    def validate_players(cls, v):
        if len(v) != 6:
            raise ValueError("A Here I Stand game requires exactly 6 players")
        factions = [p.faction for p in v]
        if len(set(factions)) != 6:
            raise ValueError("Each player must control a different faction")
        user_ids = [p.user_id for p in v]
        if len(set(user_ids)) != 6:
            raise ValueError("Duplicate players are not allowed")
        return v


class GameResult(BaseModel):
    winning_faction: Faction
    player_vp: List[dict]  # [{user_id: int, victory_points: int}]
    notes: Optional[str] = None


class GamePlayerOut(BaseModel):
    user_id: int
    name: str  # display name
    faction: Faction
    victory_points: Optional[int]
    elo_before: Optional[float]
    elo_after: Optional[float]

    model_config = {"from_attributes": True}


class GameOut(BaseModel):
    id: int
    created_by_id: int
    status: GameStatus
    winning_faction: Optional[Faction]
    notes: Optional[str]
    tournament_id: Optional[int]
    tournament_name: Optional[str]
    created_at: datetime
    completed_at: Optional[datetime]
    players: List[GamePlayerOut]

    model_config = {"from_attributes": True}


# --- Tournament ---

class TournamentCreate(BaseModel):
    name: str
    description: Optional[str] = None


class TournamentOut(BaseModel):
    id: int
    name: str
    description: Optional[str]
    created_by_id: int
    status: TournamentStatus
    created_at: datetime
    started_at: Optional[datetime]
    ended_at: Optional[datetime]

    model_config = {"from_attributes": True}


# --- Player profile ---

class PlayerGameEntry(BaseModel):
    game_id: int
    faction: Faction
    victory_points: Optional[int]
    elo_before: Optional[float]
    elo_after: Optional[float]
    won: bool
    played_at: datetime
    tournament_name: Optional[str]

    model_config = {"from_attributes": True}


class PlayerProfile(BaseModel):
    user: UserPublic
    recent_games: List[PlayerGameEntry]
    wins_by_faction: dict

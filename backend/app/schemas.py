from pydantic import BaseModel, EmailStr, field_validator
from typing import Optional, List
from datetime import datetime
from .models import UserRole, GameStatus, TournamentStatus, Faction


# --- Auth ---

class UserRegister(BaseModel):
    username: str
    email: EmailStr
    password: str

    @field_validator("username")
    @classmethod
    def username_valid(cls, v: str) -> str:
        v = v.strip()
        if len(v) < 3:
            raise ValueError("Username must be at least 3 characters")
        if len(v) > 50:
            raise ValueError("Username cannot exceed 50 characters")
        if not v.replace("_", "").replace("-", "").isalnum():
            raise ValueError("Only letters, numbers, hyphens and underscores are allowed")
        return v

    @field_validator("password")
    @classmethod
    def password_valid(cls, v: str) -> str:
        if len(v) < 6:
            raise ValueError("Password must be at least 6 characters")
        return v


class UserLogin(BaseModel):
    username: str
    password: str


class Token(BaseModel):
    access_token: str
    token_type: str


class TokenData(BaseModel):
    username: Optional[str] = None


# --- User ---

class UserPublic(BaseModel):
    id: int
    username: str
    email: str
    role: UserRole
    elo_rating: float
    games_played: int
    games_won: int
    created_at: datetime

    model_config = {"from_attributes": True}


class UserSummary(BaseModel):
    id: int
    username: str
    elo_rating: float
    games_played: int
    games_won: int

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
    username: str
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

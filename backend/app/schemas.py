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
            raise ValueError("El nombre de usuario debe tener al menos 3 caracteres")
        if len(v) > 50:
            raise ValueError("El nombre de usuario no puede superar 50 caracteres")
        if not v.replace("_", "").replace("-", "").isalnum():
            raise ValueError("Solo se permiten letras, números, guiones y guiones bajos")
        return v

    @field_validator("password")
    @classmethod
    def password_valid(cls, v: str) -> str:
        if len(v) < 6:
            raise ValueError("La contraseña debe tener al menos 6 caracteres")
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
            raise ValueError("Una partida de Here I Stand requiere exactamente 6 jugadores")
        factions = [p.faction for p in v]
        if len(set(factions)) != 6:
            raise ValueError("Cada jugador debe controlar una facción diferente")
        user_ids = [p.user_id for p in v]
        if len(set(user_ids)) != 6:
            raise ValueError("No puede haber jugadores repetidos")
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

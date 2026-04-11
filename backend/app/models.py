from sqlalchemy import Column, Integer, String, Float, Boolean, DateTime, ForeignKey, Enum, Text, UniqueConstraint
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
import enum
from .database import Base


class UserRole(str, enum.Enum):
    admin = "admin"
    player = "player"


class GameStatus(str, enum.Enum):
    pending = "pending"
    in_progress = "in_progress"
    completed = "completed"
    cancelled = "cancelled"


class TournamentStatus(str, enum.Enum):
    upcoming = "upcoming"
    in_progress = "in_progress"
    completed = "completed"


class VictoryType(str, enum.Enum):
    standard   = "standard"    # ≥25 VP
    military   = "military"
    religious  = "religious"
    domination = "domination"  # requires turn ≥4
    time_limit = "time_limit"  # turn 9 only


class GameType(str, enum.Enum):
    his = "his"
    vq  = "vq"
    tm  = "tm"


class TournamentType(str, enum.Enum):
    his       = "his"
    vq        = "vq"
    tm        = "tm"
    multigame = "multigame"


class Faction(str, enum.Enum):
    # HIS factions
    ottoman    = "ottoman"
    hapsburg   = "hapsburg"
    england    = "england"
    france     = "france"
    papacy     = "papacy"
    protestant = "protestant"
    # VQ additional factions (ottoman, england, france, protestant shared with HIS)
    spain      = "spain"
    hre        = "hre"
    # TM factions (spain, france shared; muslims/portugal new)
    muslims    = "muslims"
    portugal   = "portugal"


# Valid factions per game type (defines display/slot order)
GAME_FACTIONS: dict[str, list[str]] = {
    "his": ["ottoman", "hapsburg", "england", "france", "papacy",    "protestant"],
    "vq":  ["ottoman", "spain",    "england", "france", "hre",       "protestant"],
    "tm":  ["muslims", "portugal", "spain",   "france"],
}

# Number of players per game type
GAME_PLAYER_COUNT: dict[str, int] = {
    "his": 6,
    "vq":  6,
    "tm":  4,
}

# Base ELO per game type (HIS uses historic 5000; VQ/TM start fresh at 1000)
GAME_BASE_ELO: dict[str, float] = {
    "his": 5000.0,
    "vq":  1000.0,
    "tm":  1000.0,
}

# ELO attribute names on User model, per game type
GAME_ELO_ATTR: dict[str, str] = {
    "his": "elo_rating",
    "vq":  "elo_rating_vq",
    "tm":  "elo_rating_tm",
}

# games_played / games_won attribute names on User, per game type
GAME_STATS_ATTRS: dict[str, tuple[str, str]] = {
    "his": ("games_played",    "games_won"),
    "vq":  ("games_played_vq", "games_won_vq"),
    "tm":  ("games_played_tm", "games_won_tm"),
}


class User(Base):
    __tablename__ = "users"

    id           = Column(Integer, primary_key=True, index=True)
    first_name   = Column(String(50), nullable=False)
    last_name    = Column(String(50), nullable=False)
    email        = Column(String(100), unique=True, index=True, nullable=False)
    phone        = Column(String(30), nullable=True)
    country      = Column(String(10), nullable=True)  # ISO code or regional code
    hashed_password = Column(String(200), nullable=False)
    role         = Column(Enum(UserRole), default=UserRole.player, nullable=False)

    # Per-game ELO ratings
    elo_rating    = Column(Float, default=5000.0, nullable=False)  # HIS
    elo_rating_vq = Column(Float, default=1000.0, nullable=False)
    elo_rating_tm = Column(Float, default=1000.0, nullable=False)

    # Per-game stats
    games_played    = Column(Integer, default=0, nullable=False)   # HIS
    games_won       = Column(Integer, default=0, nullable=False)   # HIS
    games_played_vq = Column(Integer, default=0, nullable=False)
    games_won_vq    = Column(Integer, default=0, nullable=False)
    games_played_tm = Column(Integer, default=0, nullable=False)
    games_won_tm    = Column(Integer, default=0, nullable=False)

    # Global karma (across all games)
    karma_score  = Column(Float, nullable=True)
    is_active    = Column(Boolean, default=True, nullable=False)
    created_at   = Column(DateTime(timezone=True), server_default=func.now())

    game_players = relationship("GamePlayer", back_populates="user")
    reset_tokens = relationship("PasswordResetToken", back_populates="user")

    @property
    def display_name(self) -> str:
        return f"{self.first_name} {self.last_name}".strip()


class PasswordResetToken(Base):
    __tablename__ = "password_reset_tokens"

    id         = Column(Integer, primary_key=True, index=True)
    user_id    = Column(Integer, ForeignKey("users.id"), nullable=False)
    token      = Column(String(64), unique=True, index=True, nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    used       = Column(Boolean, default=False, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    user = relationship("User", back_populates="reset_tokens")


class Game(Base):
    __tablename__ = "games"

    id              = Column(Integer, primary_key=True, index=True)
    game_type       = Column(String(10), default="his", nullable=False)  # his / vq / tm
    created_by_id   = Column(Integer, ForeignKey("users.id"), nullable=False)
    status          = Column(Enum(GameStatus), default=GameStatus.pending, nullable=False)
    winning_faction = Column(Enum(Faction), nullable=True)
    turn_ended      = Column(Integer, nullable=True)
    victory_type    = Column(String(20), nullable=True)
    notes           = Column(Text, nullable=True)
    tournament_id   = Column(Integer, ForeignKey("tournaments.id"), nullable=True)
    created_at      = Column(DateTime(timezone=True), server_default=func.now())
    completed_at    = Column(DateTime(timezone=True), nullable=True)
    reported_by_id  = Column(Integer, ForeignKey("users.id"), nullable=True)
    reported_at     = Column(DateTime(timezone=True), nullable=True)
    edited_by_id    = Column(Integer, ForeignKey("users.id"), nullable=True)
    edited_at       = Column(DateTime(timezone=True), nullable=True)

    created_by = relationship("User", foreign_keys=[created_by_id])
    players    = relationship("GamePlayer", back_populates="game")
    tournament = relationship("Tournament", back_populates="games")


class GamePlayer(Base):
    __tablename__ = "game_players"

    id             = Column(Integer, primary_key=True, index=True)
    game_id        = Column(Integer, ForeignKey("games.id"), nullable=False)
    user_id        = Column(Integer, ForeignKey("users.id"), nullable=False)
    faction        = Column(Enum(Faction), nullable=False)
    final_position = Column(Integer, nullable=True)   # 1–6 for HIS/VQ, 1–4 for TM
    victory_points = Column(Integer, nullable=True)
    elo_before     = Column(Float, nullable=True)
    elo_after      = Column(Float, nullable=True)

    game = relationship("Game", back_populates="players")
    user = relationship("User", back_populates="game_players")


class Tournament(Base):
    __tablename__ = "tournaments"

    id            = Column(Integer, primary_key=True, index=True)
    name          = Column(String(100), nullable=False)
    description   = Column(Text, nullable=True)
    game_type     = Column(String(10), default="his", nullable=False)  # his/vq/tm/multigame
    created_by_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    status        = Column(Enum(TournamentStatus), default=TournamentStatus.upcoming, nullable=False)
    created_at    = Column(DateTime(timezone=True), server_default=func.now())
    started_at    = Column(DateTime(timezone=True), nullable=True)
    ended_at      = Column(DateTime(timezone=True), nullable=True)

    created_by = relationship("User", foreign_keys=[created_by_id])
    games      = relationship("Game", back_populates="tournament")


class KarmaVote(Base):
    __tablename__ = "karma_votes"

    id               = Column(Integer, primary_key=True, index=True)
    game_id          = Column(Integer, ForeignKey("games.id"), nullable=False)
    voter_id         = Column(Integer, ForeignKey("users.id"), nullable=False)
    target_id        = Column(Integer, ForeignKey("users.id"), nullable=False)
    would_play_again = Column(Boolean, nullable=False)
    created_at       = Column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        UniqueConstraint("game_id", "voter_id", "target_id", name="uq_karma_vote"),
    )

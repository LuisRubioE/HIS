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


class Faction(str, enum.Enum):
    ottoman = "ottoman"
    hapsburg = "hapsburg"
    england = "england"
    france = "france"
    papacy = "papacy"
    protestant = "protestant"


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    first_name = Column(String(50), nullable=False)
    last_name = Column(String(50), nullable=False)
    email = Column(String(100), unique=True, index=True, nullable=False)
    phone = Column(String(30), nullable=True)
    country = Column(String(10), nullable=True)  # ISO code or regional code (e.g. EUS, CYMRU)
    hashed_password = Column(String(200), nullable=False)
    role = Column(Enum(UserRole), default=UserRole.player, nullable=False)
    elo_rating = Column(Float, default=5000.0, nullable=False)
    games_played = Column(Integer, default=0, nullable=False)
    games_won = Column(Integer, default=0, nullable=False)
    karma_score = Column(Float, nullable=True)
    is_active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    game_players = relationship("GamePlayer", back_populates="user")
    reset_tokens = relationship("PasswordResetToken", back_populates="user")

    @property
    def display_name(self) -> str:
        return f"{self.first_name} {self.last_name}".strip()


class PasswordResetToken(Base):
    __tablename__ = "password_reset_tokens"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    token = Column(String(64), unique=True, index=True, nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    used = Column(Boolean, default=False, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    user = relationship("User", back_populates="reset_tokens")


class Game(Base):
    __tablename__ = "games"

    id = Column(Integer, primary_key=True, index=True)
    created_by_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    status = Column(Enum(GameStatus), default=GameStatus.pending, nullable=False)
    winning_faction = Column(Enum(Faction), nullable=True)
    turn_ended = Column(Integer, nullable=True)          # 1-9
    victory_type = Column(String(20), nullable=True)     # VictoryType value
    notes = Column(Text, nullable=True)
    tournament_id = Column(Integer, ForeignKey("tournaments.id"), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    completed_at = Column(DateTime(timezone=True), nullable=True)
    reported_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    reported_at = Column(DateTime(timezone=True), nullable=True)
    edited_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    edited_at = Column(DateTime(timezone=True), nullable=True)

    created_by = relationship("User", foreign_keys=[created_by_id])
    players = relationship("GamePlayer", back_populates="game")
    tournament = relationship("Tournament", back_populates="games")


class GamePlayer(Base):
    __tablename__ = "game_players"

    id = Column(Integer, primary_key=True, index=True)
    game_id = Column(Integer, ForeignKey("games.id"), nullable=False)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    faction = Column(Enum(Faction), nullable=False)
    final_position = Column(Integer, nullable=True)  # 1-6
    victory_points = Column(Integer, nullable=True)
    elo_before = Column(Float, nullable=True)
    elo_after = Column(Float, nullable=True)

    game = relationship("Game", back_populates="players")
    user = relationship("User", back_populates="game_players")


class Tournament(Base):
    __tablename__ = "tournaments"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(100), nullable=False)
    description = Column(Text, nullable=True)
    created_by_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    status = Column(Enum(TournamentStatus), default=TournamentStatus.upcoming, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    started_at = Column(DateTime(timezone=True), nullable=True)
    ended_at = Column(DateTime(timezone=True), nullable=True)

    created_by = relationship("User", foreign_keys=[created_by_id])
    games = relationship("Game", back_populates="tournament")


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

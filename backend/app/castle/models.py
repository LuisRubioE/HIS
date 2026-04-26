from sqlalchemy import Column, Integer, String, Boolean, DateTime, ForeignKey, Text, UniqueConstraint, JSON
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from ..database import Base


class CastleGame(Base):
    __tablename__ = "castle_games"

    id              = Column(Integer, primary_key=True)
    game_type_code  = Column(String(20), nullable=False)       # vq, tm, his, ...
    name            = Column(String(200), nullable=False)
    status          = Column(String(20), nullable=False, default="setup")
    created_by_id   = Column(Integer, ForeignKey("users.id"), nullable=False)
    current_turn    = Column(Integer, nullable=False, default=1)
    max_turns       = Column(Integer, nullable=True)
    created_at      = Column(DateTime(timezone=True), server_default=func.now())
    updated_at      = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    completed_at    = Column(DateTime(timezone=True), nullable=True)

    created_by  = relationship("User", foreign_keys=[created_by_id])
    players     = relationship("CastleGamePlayer", back_populates="game", cascade="all, delete-orphan")
    state       = relationship("CastleGameState", back_populates="game", uselist=False, cascade="all, delete-orphan")
    action_logs = relationship("CastleActionLog", back_populates="game", cascade="all, delete-orphan")


class CastleGamePlayer(Base):
    __tablename__ = "castle_game_players"
    __table_args__ = (UniqueConstraint("game_id", "user_id"),)

    id              = Column(Integer, primary_key=True)
    game_id         = Column(Integer, ForeignKey("castle_games.id", ondelete="CASCADE"), nullable=False)
    user_id         = Column(Integer, ForeignKey("users.id"), nullable=False)
    faction         = Column(String(30), nullable=True)
    seat_order      = Column(Integer, nullable=True)
    status          = Column(String(20), nullable=False, default="invited")
    joined_at       = Column(DateTime(timezone=True), nullable=True)
    current_vp      = Column(Integer, nullable=False, default=0)
    cards_next_turn = Column(Integer, nullable=False, default=0)
    # Flexible per-player state (faction-specific counters, etc.)
    extra_state     = Column(JSON, nullable=False, default=dict)

    game = relationship("CastleGame", back_populates="players")
    user = relationship("User")


class CastleGameState(Base):
    """Global mutable state for a game. Source of truth is castle_action_log;
    this table is the materialized current view."""
    __tablename__ = "castle_game_state"

    id                   = Column(Integer, primary_key=True)
    game_id              = Column(Integer, ForeignKey("castle_games.id", ondelete="CASCADE"), unique=True, nullable=False)
    current_turn         = Column(Integer, nullable=False, default=1)
    active_phase         = Column(String(50), nullable=True)  # headline, action_round_1, ...
    # TM: which castle_game_players.id currently holds the papal alliance
    papal_ally_player_id = Column(Integer, ForeignKey("castle_game_players.id"), nullable=True)
    # Overflow: game-type-specific global counters (protestant_spaces, etc.)
    extra_state          = Column(JSON, nullable=False, default=dict)

    game        = relationship("CastleGame", back_populates="state")
    papal_ally  = relationship("CastleGamePlayer", foreign_keys=[papal_ally_player_id])


class CastleCard(Base):
    """Card definition template, loaded by admin via CSV. Immutable once created."""
    __tablename__ = "castle_cards"

    id                  = Column(Integer, primary_key=True)
    game_type_code      = Column(String(20), nullable=False)
    card_natural_id     = Column(String(20), nullable=False)  # e.g. "VQ_001"
    name                = Column(String(200), nullable=False)
    deck_type           = Column(String(20), nullable=False, default="main")  # main|treasures|naval|caravan
    ops_value           = Column(Integer, nullable=False, default=0)
    # TM only: different ops value when played as headline support
    ops_value_headline  = Column(Integer, nullable=True)
    is_home_card        = Column(Boolean, nullable=False, default=False)
    # Fixed faction that receives this home card each turn (nullable = not fixed)
    home_card_faction   = Column(String(30), nullable=True)
    # Condition string for dynamic home cards, e.g. "papal_ally"
    home_card_condition = Column(String(50), nullable=True)
    available_from_turn = Column(Integer, nullable=False, default=1)
    # Condition expression for conditional entry into the deck
    available_condition = Column(String(100), nullable=True)
    # What happens after the card is played as an event
    after_event_action  = Column(String(20), nullable=False, default="discard")  # discard|remove
    # Must be played as event (not ops). Also blocks end-turn if in hand.
    mandatory_event     = Column(Boolean, nullable=False, default=False)

    UniqueConstraint("game_type_code", "card_natural_id", name="uq_castle_cards_type_id")


class CastleGameCardInstance(Base):
    """Tracks the state of each card within a specific game."""
    __tablename__ = "castle_game_card_instances"

    id                = Column(Integer, primary_key=True)
    game_id           = Column(Integer, ForeignKey("castle_games.id", ondelete="CASCADE"), nullable=False)
    card_id           = Column(Integer, ForeignKey("castle_cards.id"), nullable=False)
    # Denormalized from card for fast filtering
    deck_type         = Column(String(20), nullable=False, default="main")
    # in_deck | in_hand | discarded | removed | in_play
    state             = Column(String(20), nullable=False, default="in_deck")
    held_by_player_id = Column(Integer, ForeignKey("castle_game_players.id"), nullable=True)
    turn_entered      = Column(Integer, nullable=False, default=1)
    drawn_at          = Column(DateTime(timezone=True), nullable=True)
    played_at         = Column(DateTime(timezone=True), nullable=True)

    game           = relationship("CastleGame")
    card           = relationship("CastleCard")
    held_by_player = relationship("CastleGamePlayer", foreign_keys=[held_by_player_id])


class CastleActionLog(Base):
    """Immutable audit trail. Never UPDATE or DELETE rows in this table."""
    __tablename__ = "castle_action_log"

    id               = Column(Integer, primary_key=True)
    game_id          = Column(Integer, ForeignKey("castle_games.id", ondelete="CASCADE"), nullable=False)
    turn_number      = Column(Integer, nullable=False, default=1)
    # Nullable so the log survives user deletion
    user_id          = Column(Integer, nullable=True)
    # Snapshot of name at time of action
    user_name        = Column(String(200), nullable=False)
    action_type      = Column(String(50), nullable=False)
    card_instance_id = Column(Integer, nullable=True)  # FK added in Phase 3
    # Flexible payload; structure depends on action_type
    action_data      = Column(JSON, nullable=False, default=dict)
    sequence_number  = Column(Integer, nullable=False)
    created_at       = Column(DateTime(timezone=True), server_default=func.now())

    game = relationship("CastleGame", back_populates="action_logs")

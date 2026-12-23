from sqlalchemy import Column, Integer, String, Float, Boolean, DateTime, Date, ForeignKey, Enum, Text, UniqueConstraint, LargeBinary, JSON, Index
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from typing import Optional
import enum
from .database import Base


class City(Base):
    __tablename__ = "cities"

    id      = Column(Integer, primary_key=True)
    name    = Column(String(100), nullable=False, index=True)
    region  = Column(String(100), nullable=True)
    country = Column(String(10),  nullable=True, index=True)
    tz      = Column(String(100), nullable=True)
    tz_iana = Column(String(100), nullable=True)
    lat     = Column(Float, nullable=True)
    lon     = Column(Float, nullable=True)


class UserRole(str, enum.Enum):
    admin = "admin"
    moderator = "moderator"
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
    standard           = "standard"           # ≥25 VP (HIS/VQ) | ≥48 VP (TM)
    military           = "military"
    religious          = "religious"           # HIS / VQ only
    domination         = "domination"          # HIS/VQ: lead 2nd by ≥5 VP from turn 4 | TM: ≥7 VP gap
    time_limit         = "time_limit"          # turn 9 (HIS) | turn 7 (VQ / TM)
    catholic_rebellion = "catholic_rebellion"  # VQ only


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
    # VQ factions (spain replaces hapsburg; hre replaces papacy)
    spain      = "spain"
    hre        = "hre"
    # TM – Tanto Monta factions (spain, france shared)
    muslim     = "muslim"
    portugal   = "portugal"


# Valid factions per game type (defines display/slot order)
GAME_FACTIONS: dict[str, list[str]] = {
    "his": ["ottoman", "hapsburg", "england", "france", "papacy",    "protestant"],
    "vq":  ["ottoman", "spain",    "england", "france", "hre",       "protestant"],
    "tm":  ["muslim",  "portugal", "spain",   "france"],
}

# Number of players per game type
GAME_PLAYER_COUNT: dict[str, int] = {
    "his": 6,
    "vq":  6,
    "tm":  4,
}

# Base ELO per game type
GAME_BASE_ELO: dict[str, float] = {
    "his": 5000.0,
    "vq":  5000.0,
    "tm":  5000.0,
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
    elo_rating_vq = Column(Float, default=5000.0, nullable=False)
    elo_rating_tm = Column(Float, default=5000.0, nullable=False)

    # Per-game stats
    games_played    = Column(Integer, default=0, nullable=False)   # HIS
    games_won       = Column(Integer, default=0, nullable=False)   # HIS
    games_played_vq = Column(Integer, default=0, nullable=False)
    games_won_vq    = Column(Integer, default=0, nullable=False)
    games_played_tm = Column(Integer, default=0, nullable=False)
    games_won_tm    = Column(Integer, default=0, nullable=False)

    # Global karma (across all games)
    karma_score      = Column(Float, nullable=True)
    karma_yes_before = Column(Integer, default=0, nullable=False)  # YES votes pre-migration
    karma_no_before  = Column(Integer, default=0, nullable=False)  # NO  votes pre-migration
    import_seq   = Column(String(4), nullable=True, unique=True)    # alphanumeric ref from CSV (max 4 chars)
    is_active    = Column(Boolean, default=True, nullable=False)
    created_at   = Column(DateTime(timezone=True), server_default=func.now())
    last_login_at = Column(DateTime(timezone=True), nullable=True)
    # Last authenticated request, written at most once a minute (auth.touch_last_seen).
    last_seen_at  = Column(DateTime(timezone=True), nullable=True)

    # Profile extras
    birth_date    = Column(Date, nullable=True)
    city_legacy   = Column('city', String(100), nullable=True)   # legacy text field; use city_id instead
    timezone      = Column(String(100), nullable=True)
    timezone_iana = Column(String(100), nullable=True)
    bio           = Column(Text, nullable=True)
    city_id       = Column(Integer, ForeignKey("cities.id"), nullable=True)

    push_castle_enabled = Column(Boolean, default=False, nullable=False)

    # Colour scheme for the hub and CASTLE: "auto" follows the device,
    # "light" or "dark" pin it. Boards and maps keep their parchment either way.
    theme_pref = Column(String(8), default="auto", nullable=False, server_default="auto")

    # Language of the pages, the notifications and the emails: "en", "es" or "zh".
    # Empty: never chosen (English, and a browser's own choice is kept).
    lang_pref = Column(String(8), nullable=True)

    # Bumped to revoke all outstanding JWTs for this user (logout-everywhere /
    # password change). Tokens carry the version they were issued under and are
    # rejected when it no longer matches.
    token_version = Column(Integer, default=0, nullable=False, server_default="0")

    city_obj = relationship("City", foreign_keys=[city_id], lazy="joined")

    @property
    def city(self) -> Optional[str]:
        return self.city_obj.name if self.city_obj else self.city_legacy

    @property
    def city_region(self) -> Optional[str]:
        return self.city_obj.region if self.city_obj else None

    @property
    def city_lat(self) -> Optional[float]:
        return self.city_obj.lat if self.city_obj else None

    @property
    def city_lon(self) -> Optional[float]:
        return self.city_obj.lon if self.city_obj else None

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
    external_id     = Column(String(40), nullable=True)   # user-defined reference (from CSV game_id)
    game_type       = Column(String(10), default="his", nullable=False)  # his / vq / tm
    created_by_id   = Column(Integer, ForeignKey("users.id"), nullable=False)
    status          = Column(Enum(GameStatus), default=GameStatus.pending, nullable=False)
    winning_faction = Column(String(20), nullable=True)   # plain string for multi-game flexibility
    turn_ended      = Column(Integer, nullable=True)
    victory_type    = Column(String(20), nullable=True)
    notes           = Column(Text, nullable=True)
    is_tournament   = Column(Boolean, default=False, nullable=False)
    pre_migration   = Column(Boolean, default=False, nullable=False)
    karma_eligible  = Column(Boolean, default=True, nullable=False)
    tournament_id   = Column(Integer, ForeignKey("tournaments.id"), nullable=True)
    created_at      = Column(DateTime(timezone=True), server_default=func.now())
    completed_at    = Column(DateTime(timezone=True), nullable=True)
    reported_by_id       = Column(Integer, ForeignKey("users.id"), nullable=True)
    reported_at          = Column(DateTime(timezone=True), nullable=True)
    edited_by_id         = Column(Integer, ForeignKey("users.id"), nullable=True)
    edited_at            = Column(DateTime(timezone=True), nullable=True)
    table_moderator_id   = Column(Integer, ForeignKey("users.id"), nullable=True)
    # Tournament round/stage the table belongs to: "Round 1a", "Group 2",
    # "Play-In", "Final", "Round 3"… (free text, ordered by the tournament)
    stage                = Column(String(40), nullable=True)

    created_by       = relationship("User", foreign_keys=[created_by_id])
    table_moderator  = relationship("User", foreign_keys=[table_moderator_id])
    players       = relationship("GamePlayer", back_populates="game")
    substitutions = relationship("GameSubstitution", back_populates="game")
    tournament    = relationship("Tournament", back_populates="games")


class GamePlayer(Base):
    __tablename__ = "game_players"

    id             = Column(Integer, primary_key=True, index=True)
    game_id        = Column(Integer, ForeignKey("games.id"), nullable=False)
    user_id        = Column(Integer, ForeignKey("users.id"), nullable=False)
    faction        = Column(String(20), nullable=False)   # plain string for multi-game flexibility
    final_position = Column(Integer, nullable=True)   # 1–6 for HIS/VQ, 1–4 for TM
    victory_points = Column(Integer, nullable=True)
    elo_before     = Column(Float, nullable=True)
    elo_after      = Column(Float, nullable=True)

    game = relationship("Game", back_populates="players")
    user = relationship("User", back_populates="game_players")


class SkillRating(Base):
    """A player's OpenSkill in one game type (app/skill.py), rebuilt from the
    whole history whenever the Elo is."""
    __tablename__ = "skill_ratings"

    id        = Column(Integer, primary_key=True)
    user_id   = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    game_type = Column(String(10), nullable=False)
    mu        = Column(Float, nullable=False)
    sigma     = Column(Float, nullable=False)
    games     = Column(Integer, nullable=False, default=0)

    __table_args__ = (UniqueConstraint("user_id", "game_type", name="uq_skill_rating_user_game"),)


class SkillGameChange(Base):
    """What one seat of a game did to its player's OpenSkill (mu - 3 sigma):
    before and after. user_id is who received it (the substitution rule of the Elo)."""
    __tablename__ = "skill_game_changes"

    id             = Column(Integer, primary_key=True)
    game_player_id = Column(Integer, ForeignKey("game_players.id", ondelete="CASCADE"),
                            nullable=False, unique=True)
    user_id        = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    before         = Column(Float, nullable=False)
    after          = Column(Float, nullable=False)


class TournamentSeries(Base):
    """Top-level competition: HIS League, HIS Cup, HIS Teams…"""
    __tablename__ = "tournament_series"

    id          = Column(Integer, primary_key=True, index=True)
    name        = Column(String(100), nullable=False)
    code        = Column(String(10), unique=True, nullable=False)   # IHISL, IHISC, IHIST
    game_type   = Column(String(10), default="his", nullable=False)
    description = Column(Text, nullable=True)

    seasons = relationship("Tournament", back_populates="series")


class Tournament(Base):
    """One season/edition of a series (e.g. IHISL Season 2)."""
    __tablename__ = "tournaments"

    id            = Column(Integer, primary_key=True, index=True)
    series_id     = Column(Integer, ForeignKey("tournament_series.id"), nullable=True)
    name          = Column(String(100), nullable=False)
    code          = Column(String(20), unique=True, nullable=True)   # e.g. IHISL-S2
    season        = Column(Integer, nullable=True)                   # season number (1, 2, …)
    description   = Column(Text, nullable=True)
    game_type     = Column(String(10), default="his", nullable=False)
    created_by_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    status        = Column(Enum(TournamentStatus), default=TournamentStatus.upcoming, nullable=False)
    created_at    = Column(DateTime(timezone=True), server_default=func.now())
    started_at    = Column(DateTime(timezone=True), nullable=True)
    ended_at      = Column(DateTime(timezone=True), nullable=True)
    # cup (paired rounds to a final), league (groups, play-in, final) or swiss;
    # None = from the series code (IHISC / IHISL / IHIST)
    format        = Column(String(10), nullable=True)
    rules         = Column(Text, nullable=True)
    # points per place, "7,4,2,1,0,0" (League and Cup Season 1); None = the
    # standard table of the game (_POINTS in routers/tournaments.py)
    points        = Column(String(40), nullable=True)

    series     = relationship("TournamentSeries", back_populates="seasons")
    created_by = relationship("User", foreign_keys=[created_by_id])
    games      = relationship("Game", back_populates="tournament")
    players    = relationship("TournamentPlayer", back_populates="tournament", cascade="all, delete-orphan")
    planned_tables = relationship("TournamentPlannedTable", back_populates="tournament",
                                  cascade="all, delete-orphan", order_by="TournamentPlannedTable.id")


class TournamentPlayer(Base):
    """A player registered to compete in a tournament edition."""
    __tablename__ = "tournament_players"

    id             = Column(Integer, primary_key=True, index=True)
    tournament_id  = Column(Integer, ForeignKey("tournaments.id"), nullable=False)
    user_id        = Column(Integer, ForeignKey("users.id"), nullable=False)
    final_position = Column(Integer, nullable=True)
    disqualified   = Column(Boolean, default=False, nullable=False)
    round          = Column(Integer, default=1, nullable=False, server_default="1")
    # active | waiting (waiting list) | withdrawn
    status         = Column(String(12), default="active", nullable=False, server_default="active")
    notes          = Column(Text, nullable=True)           # shown in the standings (forfeits, replacements…)
    license        = Column(String(120), nullable=True)    # League roster: Founder, Permanent License…
    yellow_cards   = Column(Integer, default=0, nullable=False, server_default="0")
    # League: players whose slot this one took over ("1,2"); in a stage they share,
    # the replacement carries their record
    replaces       = Column(Text, nullable=True)
    joined_at      = Column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (UniqueConstraint("tournament_id", "user_id", name="uq_tournament_player"),)

    tournament = relationship("Tournament", back_populates="players")
    user       = relationship("User", foreign_keys=[user_id])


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


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id          = Column(Integer, primary_key=True, index=True)
    user_id     = Column(Integer, nullable=True)    # no FK — survives user deletion
    user_name   = Column(String(120), nullable=True)
    action      = Column(String(300), nullable=False)
    entity_type = Column(String(30), nullable=True)
    entity_id   = Column(Integer, nullable=True)
    # The entry's type (registration_requested, approved, role_changed...) and
    # what else it says ({field, from, to}, a reason...); NULL on the entries
    # shown by what they are about (games, tournaments...) and the old ones.
    event       = Column(String(40), nullable=True)
    details     = Column(JSON, nullable=True)
    created_at  = Column(DateTime(timezone=True), server_default=func.now(), index=True)

    __table_args__ = (Index("ix_audit_logs_entity", "entity_type", "entity_id"),)


class TournamentPlannedTable(Base):
    """A table of a tournament that is not a game yet: who will sit at it, as
    far as it is known. Each seat (in its game's faction order) is a confirmed
    player, a few candidates, or a text such as "Group 3 Winner":
    [{"faction", "user_id", "candidates": [user ids], "label"}]. It stops
    showing once a game with the same code exists."""
    __tablename__ = "tournament_planned_tables"

    id            = Column(Integer, primary_key=True, index=True)
    tournament_id = Column(Integer, ForeignKey("tournaments.id", ondelete="CASCADE"), nullable=False, index=True)
    code          = Column(String(20), nullable=False)
    stage         = Column(String(40), nullable=True)
    game_type     = Column(String(10), nullable=True)
    moderator_id  = Column(Integer, ForeignKey("users.id"), nullable=True)
    note          = Column(Text, nullable=True)
    seats         = Column(JSON, nullable=False, default=list)
    created_at    = Column(DateTime(timezone=True), server_default=func.now())
    updated_at    = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    tournament = relationship("Tournament", back_populates="planned_tables")
    moderator  = relationship("User", foreign_keys=[moderator_id])


class GameSubstitution(Base):
    __tablename__ = "game_substitutions"

    id                = Column(Integer, primary_key=True, index=True)
    game_id           = Column(Integer, ForeignKey("games.id"), nullable=False)
    faction           = Column(String(20), nullable=False)
    out_user_id       = Column(Integer, ForeignKey("users.id"), nullable=False)
    in_user_id        = Column(Integer, ForeignKey("users.id"), nullable=False)
    substituted_by_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    seq               = Column(Integer, nullable=False)   # 1-based, sequential within the game
    turn              = Column(Integer, nullable=True)    # game turn of the substitution; 0 = before the game began
    # came in only to help finish the table: in a tournament the result does not count for them
    helped            = Column(Boolean, nullable=False, default=False, server_default="false")
    created_at        = Column(DateTime(timezone=True), server_default=func.now())

    game           = relationship("Game", back_populates="substitutions")
    out_user       = relationship("User", foreign_keys=[out_user_id])
    in_user        = relationship("User", foreign_keys=[in_user_id])
    substituted_by = relationship("User", foreign_keys=[substituted_by_id])


class LobbyTable(Base):
    __tablename__ = "lobby_tables"

    id            = Column(Integer, primary_key=True, index=True)
    code          = Column(String(10), unique=True, nullable=False)   # F001, F002…
    game_type     = Column(String(10), nullable=False)
    created_by_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    status        = Column(String(20), default="open", nullable=False)  # open | started | cancelled
    min_karma     = Column(Float, nullable=True)
    min_rating    = Column(Float, nullable=True)
    description   = Column(Text, nullable=True)
    game_id       = Column(Integer, ForeignKey("games.id"), nullable=True)
    created_at    = Column(DateTime(timezone=True), server_default=func.now())
    started_at    = Column(DateTime(timezone=True), nullable=True)

    created_by = relationship("User", foreign_keys=[created_by_id])
    seats      = relationship("LobbyTableSeat", back_populates="table", cascade="all, delete-orphan")
    game       = relationship("Game", foreign_keys=[game_id])


class LobbyTableSeat(Base):
    __tablename__ = "lobby_table_seats"

    id           = Column(Integer, primary_key=True, index=True)
    table_id     = Column(Integer, ForeignKey("lobby_tables.id"), nullable=False)
    user_id      = Column(Integer, ForeignKey("users.id"), nullable=False)
    faction      = Column(String(20), nullable=True)   # None = player left it open
    status       = Column(String(20), nullable=False)  # invited | confirmed | declined
    invited_at   = Column(DateTime(timezone=True), nullable=True)
    responded_at = Column(DateTime(timezone=True), nullable=True)

    __table_args__ = (UniqueConstraint("table_id", "user_id", name="uq_lobby_seat"),)

    table = relationship("LobbyTable", back_populates="seats")
    user  = relationship("User", foreign_keys=[user_id])


class Notification(Base):
    __tablename__ = "notifications"

    id          = Column(Integer, primary_key=True, index=True)
    user_id     = Column(Integer, ForeignKey("users.id"), nullable=False)
    type        = Column(String(30), nullable=False)   # table_invite | game_started
    entity_type = Column(String(20), nullable=True)
    entity_id   = Column(Integer, nullable=True)
    message     = Column(String(300), nullable=False)
    read        = Column(Boolean, default=False, nullable=False)
    created_at  = Column(DateTime(timezone=True), server_default=func.now(), index=True)

    user = relationship("User", foreign_keys=[user_id])


class Achievement(Base):
    __tablename__ = "achievements"

    id             = Column(Integer, primary_key=True, index=True)
    code           = Column(String(20), unique=True, index=True, nullable=False)   # H002, H003…
    game_type      = Column(String(10), default="his", nullable=False)             # his / vq / tm
    name           = Column(String(120), nullable=False)
    description    = Column(Text, nullable=True)
    image_data     = Column(LargeBinary, nullable=True)
    image_mimetype = Column(String(50), nullable=True)
    sort_order     = Column(Integer, default=0, nullable=False)
    created_at     = Column(DateTime(timezone=True), server_default=func.now())

    awards = relationship("UserAchievement", back_populates="achievement", cascade="all, delete-orphan")


class UserAchievement(Base):
    __tablename__ = "user_achievements"

    id             = Column(Integer, primary_key=True, index=True)
    achievement_id = Column(Integer, ForeignKey("achievements.id"), nullable=False)
    user_id        = Column(Integer, ForeignKey("users.id"), nullable=False)
    game_id        = Column(Integer, ForeignKey("games.id"), nullable=True)   # the "mesa" where it was earned
    awarded_date   = Column(Date, nullable=True)
    granted_by_id  = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at     = Column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (UniqueConstraint("achievement_id", "user_id", name="uq_user_achievement"),)

    achievement = relationship("Achievement", back_populates="awards")
    user        = relationship("User", foreign_keys=[user_id])
    game        = relationship("Game", foreign_keys=[game_id])
    granted_by  = relationship("User", foreign_keys=[granted_by_id])


class PushSubscription(Base):
    __tablename__ = "push_subscriptions"

    id           = Column(Integer, primary_key=True, index=True)
    user_id      = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    endpoint     = Column(String(500), unique=True, nullable=False)
    p256dh_key   = Column(String(200), nullable=False)
    auth_key     = Column(String(50),  nullable=False)
    user_agent   = Column(String(200), nullable=True)
    created_at   = Column(DateTime(timezone=True), server_default=func.now())
    last_used_at = Column(DateTime(timezone=True), nullable=True)

    user = relationship("User", foreign_keys=[user_id])


class PendingRegistration(Base):
    __tablename__ = "pending_registrations"

    id              = Column(Integer, primary_key=True, index=True)
    first_name      = Column(String(50), nullable=False)
    last_name       = Column(String(50), nullable=False)
    email           = Column(String(100), nullable=False)
    phone           = Column(String(30), nullable=False)
    city_id         = Column(Integer, ForeignKey("cities.id"), nullable=True)
    country         = Column(String(10), nullable=True)
    birth_date      = Column(Date, nullable=True)
    bio             = Column(Text, nullable=True)
    status          = Column(String(20), nullable=False, default="pending")  # pending | approved | rejected
    admin_notes     = Column(Text, nullable=True)
    reviewed_by_id  = Column(Integer, ForeignKey("users.id"), nullable=True)
    reviewed_at     = Column(DateTime(timezone=True), nullable=True)
    ip_address      = Column(String(45), nullable=True)
    lang_pref       = Column(String(8), nullable=True)   # goes to the new account (User.lang_pref)
    created_at      = Column(DateTime(timezone=True), server_default=func.now())

    city_obj     = relationship("City", foreign_keys=[city_id], lazy="joined")
    reviewed_by  = relationship("User", foreign_keys=[reviewed_by_id])

    @property
    def city(self) -> Optional[str]:
        return self.city_obj.name if self.city_obj else None

    @property
    def city_region(self) -> Optional[str]:
        return self.city_obj.region if self.city_obj else None

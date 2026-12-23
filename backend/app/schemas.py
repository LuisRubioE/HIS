import re
from pydantic import BaseModel, EmailStr, Field, field_validator, computed_field, model_validator
from typing import Optional, List, Literal
from datetime import datetime, date
from .models import UserRole, GameStatus, TournamentStatus, Faction, VictoryType, GameType, TournamentType
from .models import GAME_FACTIONS, GAME_PLAYER_COUNT


# --- Tournament Series ---

class TournamentSeriesCreate(BaseModel):
    name: str
    code: str
    game_type: str = "his"
    description: Optional[str] = None


class TournamentSeriesOut(BaseModel):
    id: int
    name: str
    code: str
    game_type: str
    description: Optional[str]

    model_config = {"from_attributes": True}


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
    password: Optional[str] = None
    birth_date: Optional[date] = None
    city: Optional[str] = None
    timezone: Optional[str] = None
    bio: Optional[str] = Field(None, max_length=2000)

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
    email: Optional[str] = None   # hidden from unauthenticated viewers
    phone: Optional[str]
    country: Optional[str]
    role: UserRole
    # Per-game ELO ratings
    elo_rating: float
    elo_rating_vq: float = 5000.0
    elo_rating_tm: float = 5000.0
    # OpenSkill (mu - 3 sigma) by game type, for the games a player is rated in
    skills: dict = {}
    # {game type: {"rank", "of"}} among the active rated players (filled by /me)
    skill_ranks: dict = {}
    # Per-game stats
    games_played: int
    games_won: int
    games_played_vq: int = 0
    games_won_vq: int = 0
    games_played_tm: int = 0
    games_won_tm: int = 0
    # Global karma
    karma_score: Optional[float] = None
    is_active: bool
    created_at: datetime
    last_login_at: Optional[datetime] = None
    # Profile extras
    birth_date: Optional[date] = None
    city_id:      Optional[int]   = None
    city:         Optional[str]   = None
    city_region:  Optional[str]   = None
    city_lat:     Optional[float] = None
    city_lon:     Optional[float] = None
    timezone:     Optional[str]   = None
    timezone_iana: Optional[str]  = None
    bio:          Optional[str]   = None
    theme_pref:   str             = "auto"
    lang_pref:    Optional[str]   = None      # None: never chosen

    @computed_field
    @property
    def display_name(self) -> str:
        return f"{self.first_name} {self.last_name}".strip()

    model_config = {"from_attributes": True}


class UserSummary(BaseModel):
    id: int
    first_name: str
    last_name: str
    email: Optional[str] = None   # hidden from unauthenticated viewers
    country: Optional[str]
    role: str = "player"
    is_active: bool = True
    # Per-game ELO ratings
    elo_rating: float
    elo_rating_vq: float = 5000.0
    elo_rating_tm: float = 5000.0
    # OpenSkill (mu - 3 sigma) by game type, for the games a player is rated in
    skills: dict = {}
    # Per-game stats
    games_played: int
    games_won: int
    games_played_vq: int = 0
    games_won_vq: int = 0
    games_played_tm: int = 0
    games_won_tm: int = 0
    # Global karma
    karma_score: Optional[float] = None
    # Last completed game date (injected by the ranking endpoint)
    last_game_at: Optional[datetime] = None
    last_login_at: Optional[datetime] = None
    tournaments_count: int = 0
    # Podiums in completed tournaments (ranking page medals): [{position, name}]
    honours: List[dict] = []
    # OpenSkill in the game asked for (injected by the ranking endpoint)
    skill: Optional[float] = None
    skill_mu: Optional[float] = None
    skill_sigma: Optional[float] = None

    @computed_field
    @property
    def display_name(self) -> str:
        return f"{self.first_name} {self.last_name}".strip()

    model_config = {"from_attributes": True}


class ProfileSelfUpdate(BaseModel):
    """Fields a player can edit in their own profile (non-admin)."""
    country:    Optional[str] = None
    bio:        Optional[str] = Field(None, max_length=2000)
    birth_date: Optional[date] = None
    city_id:    Optional[int] = None
    theme_pref: Optional[Literal["auto", "light", "dark"]] = None
    lang_pref:  Optional[Literal["en", "es", "zh"]] = None


# --- Registration ---

class RegistrationRequest(BaseModel):
    first_name: str
    last_name:  str
    email:      EmailStr
    phone:      str
    city_id:    Optional[int] = None
    country:    Optional[str] = None
    birth_date: Optional[date] = None
    bio:        Optional[str] = Field(None, max_length=2000)
    lang_pref:  Optional[Literal["en", "es", "zh"]] = None

    @field_validator("first_name", "last_name")
    @classmethod
    def name_valid(cls, v: str) -> str:
        v = v.strip()
        if len(v) < 1:
            raise ValueError("This field is required")
        if len(v) > 50:
            raise ValueError("Cannot exceed 50 characters")
        return v

    @field_validator("phone")
    @classmethod
    def phone_valid(cls, v: str) -> str:
        v = v.strip()
        if not v.startswith("+"):
            raise ValueError("Phone must start with +")
        # Strip formatting chars: spaces, hyphens, parentheses
        digits = v[1:].replace(" ", "").replace("-", "").replace("(", "").replace(")", "")
        if not digits.isdigit():
            raise ValueError("Phone must contain only digits after +")
        if len(digits) < 7 or len(digits) > 15:
            raise ValueError("Phone must be 7–15 digits long")
        return v

    @field_validator("country")
    @classmethod
    def country_valid(cls, v: Optional[str]) -> Optional[str]:
        if v and (len(v) < 2 or len(v) > 10):
            raise ValueError("Country code must be between 2 and 10 characters")
        return v.upper() if v else v


class RegistrationOut(BaseModel):
    id:             int
    first_name:     str
    last_name:      str
    email:          str
    phone:          str
    city_id:        Optional[int]      = None
    city:           Optional[str]      = None
    city_region:    Optional[str]      = None
    country:        Optional[str]      = None
    birth_date:     Optional[date]     = None
    bio:            Optional[str]      = None
    status:         str
    admin_notes:    Optional[str]      = None
    reviewed_by_id: Optional[int]      = None
    reviewed_at:    Optional[datetime] = None
    ip_address:     Optional[str]      = None
    created_at:     datetime

    model_config = {"from_attributes": True}


class RegistrationReview(BaseModel):
    action:      str  # "approve" | "reject"
    admin_notes: Optional[str] = None
    # Optional overrides applied before creating the user (approve only)
    first_name:  Optional[str] = None
    last_name:   Optional[str] = None
    email:       Optional[str] = None
    phone:       Optional[str] = None
    country:     Optional[str] = None
    bio:         Optional[str] = Field(None, max_length=2000)

    @field_validator("action")
    @classmethod
    def action_valid(cls, v: str) -> str:
        if v not in ("approve", "reject"):
            raise ValueError("action must be 'approve' or 'reject'")
        return v


# --- Game ---

class GamePlayerIn(BaseModel):
    user_id: int
    faction: Faction


class GameCreate(BaseModel):
    game_type: GameType = GameType.his
    players: List[GamePlayerIn]
    tournament_id: Optional[int] = None
    external_id: str
    notes: Optional[str] = Field(None, max_length=5000)
    table_moderator_id: Optional[int] = None
    stage: Optional[str] = Field(None, max_length=40)

    @model_validator(mode="after")
    def validate_game(self) -> "GameCreate":
        gt = self.game_type.value
        expected_count = GAME_PLAYER_COUNT[gt]
        valid_factions = set(GAME_FACTIONS[gt])

        if len(self.players) != expected_count:
            raise ValueError(f"A {gt.upper()} game requires exactly {expected_count} players")

        factions = [p.faction.value for p in self.players]
        if set(factions) != valid_factions:
            raise ValueError(
                f"Invalid faction selection for {gt.upper()} – must use exactly: {', '.join(valid_factions)}"
            )

        user_ids = [p.user_id for p in self.players]
        if len(set(user_ids)) != expected_count:
            raise ValueError("Duplicate players are not allowed")

        return self


class PlayerResultIn(BaseModel):
    user_id: int
    final_position: int
    victory_points: Optional[int] = None

    @field_validator("victory_points")
    @classmethod
    def vp_valid(cls, v: Optional[int]) -> Optional[int]:
        if v is not None and v > 99:
            raise ValueError("Victory points value is too high")
        return v


class GamePatch(BaseModel):
    notes: Optional[str] = Field(None, max_length=5000)
    external_id: Optional[str] = None
    tournament_id: Optional[int] = None       # ≤0 means "friendly" (clear tournament)
    players: Optional[List[GamePlayerIn]] = None  # None = don't change players
    table_moderator_id: Optional[int] = None  # -1 = clear; positive int = set; None = no change
    stage: Optional[str] = Field(None, max_length=40)   # "" = clear; None = no change


class GameResult(BaseModel):
    player_results: List[PlayerResultIn]
    turn_ended: int
    victory_type: VictoryType
    notes: Optional[str] = Field(None, max_length=5000)

    @field_validator("turn_ended")
    @classmethod
    def turn_valid(cls, v: int) -> int:
        if not 1 <= v <= 9:
            raise ValueError("Turn must be between 1 and 9")
        return v

    @model_validator(mode="after")
    def check_rules(self) -> "GameResult":
        n = len(self.player_results)
        positions = sorted(r.final_position for r in self.player_results)
        if positions != list(range(1, n + 1)):
            raise ValueError(f"Positions 1–{n} must each be assigned to exactly one player")

        if self.victory_type == VictoryType.domination and self.turn_ended < 4:
            raise ValueError("Domination victory requires turn 4 or later")
        if self.victory_type == VictoryType.time_limit and self.turn_ended not in (7, 9):
            raise ValueError("Time Limit victory can only occur on turn 7 (VQ/TM) or turn 9 (HIS)")

        vp = {r.final_position: r.victory_points for r in self.player_results}

        # Standard victory: minimum VP threshold (TM=4 players → 48, others → 25)
        if self.victory_type == VictoryType.standard and vp.get(1) is not None:
            min_vp = 48 if n == 4 else 25
            if vp[1] < min_vp:
                raise ValueError(f"Standard victory: winner must have ≥{min_vp} VP")

        # Domination victory: winner must lead 2nd by a margin (TM → 7, others → 5)
        if self.victory_type == VictoryType.domination:
            if vp.get(1) is not None and vp.get(2) is not None:
                min_gap = 7 if n == 4 else 5
                if vp[1] - vp[2] < min_gap:
                    raise ValueError(f"Domination victory: winner must lead 2nd place by ≥{min_gap} VP")

        # VP ordering:
        # 1st vs 2nd: only for victory types where ranking score matters
        # 2nd and below: always non-increasing
        ranked_types = {VictoryType.standard, VictoryType.domination, VictoryType.time_limit}
        ordinals = ["1st", "2nd", "3rd", "4th", "5th", "6th"]
        for pos in range(1, n):
            if vp.get(pos) is None or vp.get(pos + 1) is None:
                continue
            if pos == 1 and self.victory_type not in ranked_types:
                continue  # 1st may have fewer VP than 2nd in military/religious/catholic_rebellion
            if vp[pos] < vp[pos + 1]:
                raise ValueError(
                    f"{ordinals[pos - 1]} place cannot have fewer VP than {ordinals[pos]} place"
                )

        return self


class GamePlayerOut(BaseModel):
    user_id: int
    name: str
    country: Optional[str] = None
    faction: str   # plain string to support his/vq/tm factions
    final_position: Optional[int]
    victory_points: Optional[int]
    elo_before: Optional[float]
    elo_after: Optional[float]
    # OpenSkill (mu - 3 sigma) of whoever received this seat's result
    skill_before: Optional[float] = None
    skill_after: Optional[float] = None
    # Current OpenSkill of the seat's player (shown while the game is not completed)
    skill_now: Optional[float] = None

    model_config = {"from_attributes": True}


class PlannedSeatIn(BaseModel):
    faction: Optional[str] = None
    user_id: Optional[int] = None
    candidates: List[int] = []
    label: Optional[str] = Field(None, max_length=80)


class PlannedTableIn(BaseModel):
    code: str = Field(..., min_length=1, max_length=20)
    stage: Optional[str] = Field(None, max_length=40)
    moderator_id: Optional[int] = None
    note: Optional[str] = Field(None, max_length=1000)
    seats: List[PlannedSeatIn] = []


class SubstituteIn(BaseModel):
    faction: str
    in_user_id: int
    turn: Optional[int] = Field(None, ge=0, le=10)   # 0 = before the game began
    helped: bool = False                             # only came in to help finish the table


class SubstitutionPatch(BaseModel):
    turn: Optional[int] = Field(None, ge=0, le=10)
    helped: Optional[bool] = None


class SubstitutionOut(BaseModel):
    id: int
    faction: str
    out_user_id: int
    out_user_name: str
    in_user_id: int
    in_user_name: str
    seq: int
    turn: Optional[int] = None
    helped: bool = False
    created_at: datetime

    model_config = {"from_attributes": True}


class GameOut(BaseModel):
    id: int
    external_id: Optional[str] = None
    game_type: str = "his"
    created_by_id: int
    status: GameStatus
    winning_faction: Optional[str]   # plain string to support all game types
    turn_ended: Optional[int]
    victory_type: Optional[str]
    notes: Optional[str]
    tournament_id: Optional[int]
    tournament_name: Optional[str]
    created_at: datetime
    completed_at: Optional[datetime]
    reported_by_id: Optional[int] = None
    reported_by_name: Optional[str] = None
    reported_at: Optional[datetime] = None
    edited_by_id: Optional[int] = None
    edited_by_name: Optional[str] = None
    edited_at: Optional[datetime] = None
    table_moderator_id: Optional[int] = None
    table_moderator_name: Optional[str] = None
    stage: Optional[str] = None
    players: List[GamePlayerOut]
    substitutions: List[SubstitutionOut] = []

    model_config = {"from_attributes": True}


# --- Tournament ---

class TournamentCreate(BaseModel):
    series_id: int
    name: str
    season: Optional[int] = None
    description: Optional[str] = None


class TournamentPatch(BaseModel):
    description: Optional[str] = None
    rules: Optional[str] = None
    format: Optional[Literal["cup", "league", "swiss", ""]] = None   # "" = from the series
    points: Optional[str] = None      # "7,4,2,1,0,0"; "" = the standard table

    @field_validator("points")
    @classmethod
    def _points_list(cls, v):
        if v is None:
            return v
        v = v.replace(" ", "")
        if v and not re.fullmatch(r"\d{1,5}(,\d{1,5}){1,7}", v):
            raise ValueError("Points per place: whole numbers separated by commas, e.g. 7,4,2,1,0,0")
        return v


class TournamentOut(BaseModel):
    id: int
    name: str
    code: Optional[str] = None
    season: Optional[int] = None
    series_id: Optional[int] = None
    series_code: Optional[str] = None   # populated manually from relationship
    series_name: Optional[str] = None
    description: Optional[str]
    game_type: str = "his"
    created_by_id: int
    status: TournamentStatus
    created_at: datetime
    started_at: Optional[datetime]
    ended_at: Optional[datetime]
    player_count: int = 0
    top_players: List["TournamentPlayerOut"] = []
    summary: Optional[dict] = None      # the list page: stages and progress, latest results, years

    model_config = {"from_attributes": True}


class TournamentPlayerOut(BaseModel):
    user_id: int
    user_name: str
    country: Optional[str] = None
    final_position: Optional[int]
    disqualified: bool
    round: int = 1
    status: str = "active"
    notes: Optional[str] = None
    license: Optional[str] = None
    yellow_cards: int = 0
    replaces: List[int] = []
    joined_at: datetime
    games_count: int = 0
    wins_count: int = 0
    elo: Optional[float] = None

    model_config = {"from_attributes": True}


class TournamentPlayerPatch(BaseModel):
    round: Optional[int] = None
    status: Optional[Literal["active", "waiting", "withdrawn"]] = None
    notes: Optional[str] = Field(None, max_length=2000)
    license: Optional[str] = Field(None, max_length=120)
    yellow_cards: Optional[int] = Field(None, ge=0, le=9)
    replaces: Optional[List[int]] = None


class TournamentStandingRow(BaseModel):
    user_id: int
    user_name: str
    country: Optional[str] = None
    round: int = 1
    games_count: int = 0
    points: int = 0
    avg_points: float = 0.0
    buchholtz: int = 0
    total_vp: int = 0
    avg_vp: float = 0.0
    disqualified: bool = False
    wins: int = 0
    faults: int = 0                          # forfeits / removals (substituted out)
    cells: dict = {}                         # stage -> table code, "BYE" or "DISQ"
    cell_seats: dict = {}                    # stage -> [{code, faction, game_type, helped | left}]
    notes: Optional[str] = None
    rating: Optional[float] = None

    model_config = {"from_attributes": True}


class TournamentDetailOut(BaseModel):
    id: int
    name: str
    code: Optional[str] = None
    season: Optional[int] = None
    series_id: Optional[int] = None
    series_code: Optional[str] = None
    series_name: Optional[str] = None
    description: Optional[str]
    game_type: str = "his"
    created_by_id: int
    status: TournamentStatus
    created_at: datetime
    started_at: Optional[datetime]
    ended_at: Optional[datetime]
    players: List[TournamentPlayerOut] = []
    standings: List[TournamentStandingRow] = []
    game_count: int = 0
    completed_game_count: int = 0
    format: Optional[str] = None             # effective format: cup | league | swiss | None
    rules: Optional[str] = None
    points: Optional[str] = None             # the tournament's own points per place; None = standard
    stages: List[str] = []                   # stage names in play order
    stage_tables: List[dict] = []            # per-stage standings (league groups, play-in, final)
    league_outlook: Optional[dict] = None    # League: provisional Play-In tables and the Final's seats
    schedule: List[dict] = []                # every table, by stage, pending ones included

    model_config = {"from_attributes": True}


class TournamentRanking(BaseModel):
    user_id: int
    final_position: int


class TournamentClose(BaseModel):
    rankings: List[TournamentRanking]


class PlayerTournamentEntry(BaseModel):
    tournament_id: int
    tournament_name: str
    series_name: Optional[str] = None
    series_code: Optional[str] = None
    game_type: str
    season: Optional[int] = None
    status: str
    final_position: Optional[int] = None
    disqualified: bool = False
    ended_at: Optional[datetime] = None
    games_count: int = 0
    wins_count: int = 0


# --- Player profile ---

class PlayerGameEntry(BaseModel):
    game_id: int
    external_id: Optional[str] = None
    game_type: str = "his"
    faction: str   # plain string to support all game types
    final_position: Optional[int]
    victory_points: Optional[int]
    elo_before: Optional[float]
    elo_after: Optional[float]
    skill_before: Optional[float] = None
    skill_after: Optional[float] = None
    won: bool
    played_at: datetime
    tournament_name: Optional[str]

    model_config = {"from_attributes": True}


class PlayerProfile(BaseModel):
    user: UserPublic
    recent_games: List[PlayerGameEntry]
    wins_by_faction: dict
    games_by_faction: dict = {}
    avg_victory_points: Optional[float]
    tournaments: List[PlayerTournamentEntry] = []
    bio: Optional[str] = None
    # OpenSkill in this game: {shown, mu, sigma, games, rank, of}; None if never rated
    skill: Optional[dict] = None


# --- Karma ---

class KarmaVoteIn(BaseModel):
    target_id: int
    would_play_again: bool


class KarmaFormSubmit(BaseModel):
    votes: List[KarmaVoteIn]


class KarmaPendingPlayer(BaseModel):
    id: int
    name: str


class KarmaPendingGame(BaseModel):
    game_id: int
    external_id: Optional[str] = None
    completed_at: Optional[datetime]
    players: List[KarmaPendingPlayer]


# --- Audit Log ---

class AuditLogEntry(BaseModel):
    id: int
    user_id: Optional[int] = None
    user_name: Optional[str] = None
    action: str
    entity_type: Optional[str] = None
    entity_id: Optional[int] = None
    created_at: datetime

    model_config = {"from_attributes": True}


# --- Lobby ---

class LobbyTableCreate(BaseModel):
    game_type: GameType
    description: Optional[str] = None
    min_karma: Optional[float] = None
    min_rating: Optional[float] = None
    faction: Optional[str] = None          # creator's own faction; None = open
    invited_user_ids: List[int] = []


class LobbyTableEdit(BaseModel):
    description: Optional[str] = None
    min_karma: Optional[float] = None
    min_rating: Optional[float] = None


class LobbyInviteIn(BaseModel):
    user_id: int


class LobbyJoinIn(BaseModel):
    faction: Optional[str] = None          # None = open


class LobbyRespondIn(BaseModel):
    accept: bool
    faction: Optional[str] = None          # chosen faction when accepting; None = open


class LobbyTableSeatOut(BaseModel):
    user_id: int
    user_name: str
    country: Optional[str] = None
    faction: Optional[str]
    status: str                            # invited | confirmed

    model_config = {"from_attributes": True}


class LobbyTableOut(BaseModel):
    id: int
    code: str
    game_type: str
    created_by_id: int
    created_by_name: str
    status: str                            # open | started | cancelled
    min_karma: Optional[float]
    min_rating: Optional[float]
    description: Optional[str]
    created_at: datetime
    started_at: Optional[datetime]
    total_seats: int
    seats: List[LobbyTableSeatOut]
    game_id: Optional[int] = None

    model_config = {"from_attributes": True}


class LobbyListOut(BaseModel):
    my_seats: List[LobbyTableOut]          # tables where I have a seat
    available: List[LobbyTableOut]         # open tables I can join
    staff_visible: List[LobbyTableOut] = []  # other open tables, visible to admins/moderators only


# --- Notifications ---

class NotificationOut(BaseModel):
    id: int
    type: str
    entity_type: Optional[str]
    entity_id: Optional[int]
    message: str
    read: bool
    created_at: datetime

    model_config = {"from_attributes": True}


class NotificationCountOut(BaseModel):
    total: int
    karma_pending: int
    unread_notifications: int


# --- Achievements ---

class AchievementCreate(BaseModel):
    code: str
    name: str
    game_type: str = "his"
    description: Optional[str] = None
    sort_order: Optional[int] = None

    @field_validator("code")
    @classmethod
    def code_valid(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Code is required")
        if len(v) > 20:
            raise ValueError("Code cannot exceed 20 characters")
        return v

    @field_validator("name")
    @classmethod
    def name_valid(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Name is required")
        if len(v) > 120:
            raise ValueError("Name cannot exceed 120 characters")
        return v


class AchievementUpdate(BaseModel):
    code: Optional[str] = None
    name: Optional[str] = None
    game_type: Optional[str] = None
    description: Optional[str] = None
    sort_order: Optional[int] = None


class AchievementOut(BaseModel):
    id: int
    code: str
    game_type: str
    name: str
    description: Optional[str] = None
    has_image: bool = False
    sort_order: int = 0
    award_count: int = 0

    model_config = {"from_attributes": True}


class AchievementAwardOut(BaseModel):
    id: int
    user_id: int
    user_name: str
    country: Optional[str] = None
    game_id: Optional[int] = None
    game_external_id: Optional[str] = None
    awarded_date: Optional[date] = None
    granted_by_id: Optional[int] = None
    granted_by_name: Optional[str] = None
    created_at: datetime


class AchievementDetailOut(AchievementOut):
    awards: List[AchievementAwardOut] = []


class UserAchievementEntry(BaseModel):
    """One earned achievement, as shown on a player's profile."""
    achievement_id: int
    code: str
    name: str
    description: Optional[str] = None
    game_type: str = "his"
    has_image: bool = False
    game_id: Optional[int] = None
    game_external_id: Optional[str] = None
    awarded_date: Optional[date] = None


class AchievementGrantIn(BaseModel):
    user_id: int
    game_id: int                       # the mesa where the player earned it
    awarded_date: Optional[date] = None  # defaults to the game's completion date


# --- Self-service password change ---

class ChangePassword(BaseModel):
    current_password: str
    new_password: str

    @field_validator("new_password")
    @classmethod
    def pw_valid(cls, v: str) -> str:
        if len(v) < 6:
            raise ValueError("Password must be at least 6 characters")
        return v

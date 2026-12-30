from sqlalchemy import (Column, Integer, BigInteger, String, Boolean, Date, DateTime, ForeignKey, Text,
                        UniqueConstraint, JSON, Index, LargeBinary)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func, text

from ..database import Base


class CastleGame(Base):
    __tablename__ = "castle_games"

    id              = Column(Integer, primary_key=True)
    game_type_code  = Column(String(20), nullable=False)
    name            = Column(String(200), nullable=False)
    status          = Column(String(20), nullable=False, default="active")
    created_by_id   = Column(Integer, ForeignKey("users.id"), nullable=False)
    current_turn    = Column(Integer, nullable=False, default=1)
    max_turns       = Column(Integer, nullable=True)
    game_variables  = Column(JSON, nullable=False, default=dict)  # catholic_league, custom values
    created_at      = Column(DateTime(timezone=True), server_default=func.now())
    updated_at      = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    completed_at    = Column(DateTime(timezone=True), nullable=True)
    deleted_at      = Column(DateTime(timezone=True), nullable=True)
    # Phase 0: bumped by every recorded command (castle/commands.py).
    state_version   = Column(Integer, nullable=False, default=0, server_default="0")

    created_by  = relationship("User", foreign_keys=[created_by_id])
    # Ordered: code walks the players to deal cards in turn, so their order must
    # not depend on how the database happens to return the rows.
    players     = relationship("CastleGamePlayer", back_populates="game", cascade="all, delete-orphan",
                               order_by="CastleGamePlayer.id")
    state       = relationship("CastleGameState", back_populates="game", uselist=False, cascade="all, delete-orphan")
    action_logs = relationship("CastleActionLog", back_populates="game", cascade="all, delete-orphan")


class CastleGamePlayer(Base):
    __tablename__ = "castle_game_players"
    __table_args__ = (
        UniqueConstraint("game_id", "faction", name="uq_castle_game_players_game_faction"),
        Index("idx_castle_game_players_user", "user_id"),
    )

    id              = Column(Integer, primary_key=True)
    game_id         = Column(Integer, ForeignKey("castle_games.id", ondelete="CASCADE"), nullable=False)
    user_id         = Column(Integer, ForeignKey("users.id"), nullable=False)
    faction         = Column(String(30), nullable=True)
    seat_order      = Column(Integer, nullable=True)
    status               = Column(String(20), nullable=False, default="confirmed")
    joined_at            = Column(DateTime(timezone=True), server_default=func.now())
    current_vp           = Column(Integer, nullable=False, default=0)
    cards_next_turn      = Column(Integer, nullable=False, default=0)
    passed_current_turn  = Column(Boolean, nullable=False, default=False)
    extra_state          = Column(JSON, nullable=False, default=dict)

    game = relationship("CastleGame", back_populates="players")
    user = relationship("User")

    @property
    def user_display_name(self):
        return self.user.display_name if self.user else None

    @property
    def is_moderator(self):
        return self.faction == "moderator"


class CastleGameState(Base):
    __tablename__ = "castle_game_state"

    id                   = Column(Integer, primary_key=True)
    game_id              = Column(Integer, ForeignKey("castle_games.id", ondelete="CASCADE"), unique=True, nullable=False)
    current_turn         = Column(Integer, nullable=False, default=1)
    active_phase         = Column(String(50), nullable=True)
    papal_ally_player_id = Column(Integer, ForeignKey("castle_game_players.id"), nullable=True)
    extra_state          = Column(JSON, nullable=False, default=dict)

    game        = relationship("CastleGame", back_populates="state")
    papal_ally  = relationship("CastleGamePlayer", foreign_keys=[papal_ally_player_id])


class CastleCard(Base):
    """Card definition template, loaded by admin via CSV."""
    __tablename__ = "castle_cards"

    id                  = Column(Integer, primary_key=True)
    game_type_code      = Column(String(20), nullable=False)
    card_natural_id     = Column(String(20), nullable=False)
    name                = Column(String(200), nullable=False)
    description         = Column(Text, nullable=True)
    card_type           = Column(String(20), nullable=True)   # home|mandatory|event|response|combat|treasure
    deck_type           = Column(String(20), nullable=False, default="main")
    ops_value           = Column(Integer, nullable=False, default=0)
    ops_value_headline  = Column(Integer, nullable=True)
    is_home_card        = Column(Boolean, nullable=False, default=False)
    home_card_faction   = Column(String(30), nullable=True)
    home_card_condition = Column(String(50), nullable=True)
    available_from_turn = Column(Integer, nullable=False, default=1)
    available_condition = Column(String(100), nullable=True)
    after_event_action  = Column(String(20), nullable=False, default="discard")  # discard|remove|sometimes
    mandatory_event     = Column(Boolean, nullable=False, default=False)
    # PIP "aligned" cards: a card assigned to a faction. Played by its own
    # faction it behaves like a normal event (event OR ops, player's choice);
    # played by any other faction it is forced to event AND ops (no choice).
    aligned_faction     = Column(String(30), nullable=True)

    UniqueConstraint("game_type_code", "card_natural_id", name="uq_castle_cards_type_id")


class CastleGameCardInstance(Base):
    """Tracks the state of each card within a specific game."""
    __tablename__ = "castle_game_card_instances"

    __table_args__ = (
        Index("idx_castle_card_instances_game", "game_id"),
    )

    id                = Column(Integer, primary_key=True)
    game_id           = Column(Integer, ForeignKey("castle_games.id", ondelete="CASCADE"), nullable=False)
    card_id           = Column(Integer, ForeignKey("castle_cards.id"), nullable=False)
    deck_type         = Column(String(20), nullable=False, default="main")
    # in_deck | in_hand | discarded | removed | in_play | on_noble, npp_hand (CoS: games/cos/noble_cards.py) | ...
    state             = Column(String(20), nullable=False, default="in_deck")
    secret            = Column(Boolean, nullable=False, default=False)
    draw_order        = Column(Integer, nullable=True)
    held_by_player_id = Column(Integer, ForeignKey("castle_game_players.id"), nullable=True)
    turn_entered      = Column(Integer, nullable=False, default=1)
    drawn_at          = Column(DateTime(timezone=True), nullable=True)
    played_at         = Column(DateTime(timezone=True), nullable=True)
    # Only meaningful when state == "stored_loot". 1-based index of the loot
    # box this card belongs to. Some factions have multiple loot containers
    # (see deck_engine.LOOT_CONTAINERS_PER_FACTION). NULL for non-loot cards
    # and for legacy stored_loot rows that predate the multi-container feature
    # (treated as container 1 at read time).
    loot_container    = Column(Integer, nullable=True)

    game           = relationship("CastleGame")
    card           = relationship("CastleCard")
    held_by_player = relationship("CastleGamePlayer", foreign_keys=[held_by_player_id])


class CastleActionLog(Base):
    """Immutable audit trail — never UPDATE or DELETE rows."""
    __tablename__ = "castle_action_log"
    # This is the largest, fastest-growing CASTLE table. Two composite indexes
    # cover its hot paths: MAX(created_at) GROUP BY game_id (games-list
    # last-activity) and the per-write next-sequence lookup (game_id + seq).
    __table_args__ = (
        Index("idx_castle_action_log_game_created", "game_id", "created_at"),
        Index("idx_castle_action_log_game_seq", "game_id", "sequence_number"),
    )

    id               = Column(Integer, primary_key=True)
    game_id          = Column(Integer, ForeignKey("castle_games.id", ondelete="CASCADE"), nullable=False)
    turn_number      = Column(Integer, nullable=False, default=1)
    user_id          = Column(Integer, nullable=True)
    user_name        = Column(String(200), nullable=False)
    action_type      = Column(String(50), nullable=False)
    card_instance_id = Column(Integer, nullable=True)
    action_data      = Column(JSON, nullable=False, default=dict)
    sequence_number  = Column(Integer, nullable=False)
    created_at       = Column(DateTime(timezone=True), server_default=func.now())

    game = relationship("CastleGame", back_populates="action_logs")


class CastleShownCard(Base):
    """Records a card privately shown from one player to another."""
    __tablename__ = "castle_shown_cards"

    id               = Column(Integer, primary_key=True)
    game_id          = Column(Integer, ForeignKey("castle_games.id", ondelete="CASCADE"), nullable=False)
    from_player_id   = Column(Integer, ForeignKey("castle_game_players.id", ondelete="CASCADE"), nullable=False)
    to_user_id       = Column(Integer, ForeignKey("users.id"), nullable=False)
    to_faction       = Column(String(30), nullable=True)
    card_instance_id = Column(Integer, ForeignKey("castle_game_card_instances.id"), nullable=False)
    turn_number      = Column(Integer, nullable=False)
    show_type        = Column(String(10), nullable=False, default="card")  # 'card' | 'hand'
    created_at       = Column(DateTime(timezone=True), server_default=func.now())

    from_player  = relationship("CastleGamePlayer", foreign_keys=[from_player_id])
    card_instance = relationship("CastleGameCardInstance")


# ── Diplomacy phase ──────────────────────────────────────────────────────────

class CastleDiplomacyPhase(Base):
    """One diplomacy phase per (game, turn). Tracks impulse-order progress."""
    __tablename__ = "castle_diplomacy_phases"
    __table_args__ = (UniqueConstraint("game_id", "turn_number",
                                       name="uq_castle_diplomacy_phase_game_turn"),)

    id                     = Column(Integer, primary_key=True)
    game_id                = Column(Integer, ForeignKey("castle_games.id", ondelete="CASCADE"), nullable=False)
    turn_number            = Column(Integer, nullable=False)
    status                 = Column(String(20), nullable=False, default="active")   # active | completed
    current_proposer_index = Column(Integer, nullable=False, default=0)             # 0=ottoman .. 5=protestant
    created_at             = Column(DateTime(timezone=True), server_default=func.now())
    completed_at           = Column(DateTime(timezone=True), nullable=True)

    game      = relationship("CastleGame")
    proposals = relationship("CastleDiplomacyProposal", back_populates="phase",
                             cascade="all, delete-orphan",
                             order_by="CastleDiplomacyProposal.id")


class CastleDiplomacyProposal(Base):
    """A single proposal sent from one faction to another inside a diplomacy phase."""
    __tablename__ = "castle_diplomacy_proposals"

    id           = Column(Integer, primary_key=True)
    phase_id     = Column(Integer, ForeignKey("castle_diplomacy_phases.id", ondelete="CASCADE"), nullable=False, index=True)
    from_faction = Column(String(20), nullable=False)
    to_faction   = Column(String(20), nullable=False)
    text         = Column(String(1000), nullable=False)
    status       = Column(String(20), nullable=False, default="pending")  # pending | accepted | declined
    mod_added    = Column(Boolean, nullable=False, default=False)
    mod_edited   = Column(Boolean, nullable=False, default=False)
    created_at   = Column(DateTime(timezone=True), server_default=func.now())
    responded_at = Column(DateTime(timezone=True), nullable=True)

    phase = relationship("CastleDiplomacyPhase", back_populates="proposals")


# ── Headlines phase (TM only) ────────────────────────────────────────────────

class CastleHeadlinesPhase(Base):
    """One headlines phase per (game, turn). Tracks submissions and the
    sequential resolution of ranks 1..4."""
    __tablename__ = "castle_headlines_phases"
    __table_args__ = (UniqueConstraint("game_id", "turn_number",
                                       name="uq_castle_headlines_phase_game_turn"),)

    id            = Column(Integer, primary_key=True)
    game_id       = Column(Integer, ForeignKey("castle_games.id", ondelete="CASCADE"), nullable=False)
    turn_number   = Column(Integer, nullable=False)
    # pending | revealed | completed
    status        = Column(String(20), nullable=False, default="pending")
    # 1..4 once status='revealed', advancing as each rank is resolved.
    # 5 represents "rank 4 has finished too" (i.e. ready to complete).
    current_rank  = Column(Integer, nullable=False, default=0)
    # JSON: state for rank #2's d6 (rolled by the system) and #4's minor power pick.
    extra_state   = Column(JSON, nullable=False, default=dict)
    created_at    = Column(DateTime(timezone=True), server_default=func.now())
    revealed_at   = Column(DateTime(timezone=True), nullable=True)
    completed_at  = Column(DateTime(timezone=True), nullable=True)

    game        = relationship("CastleGame")
    submissions = relationship(
        "CastleHeadlinesSubmission",
        back_populates="phase",
        cascade="all, delete-orphan",
        order_by="CastleHeadlinesSubmission.id",
    )


class CastleHeadlinesSubmission(Base):
    """A single player's secret pick of {headline, support} during a Headlines
    phase. Holds the assigned rank after reveal."""
    __tablename__ = "castle_headlines_submissions"
    __table_args__ = (UniqueConstraint("phase_id", "player_id",
                                       name="uq_castle_headlines_submission_phase_player"),)

    id                          = Column(Integer, primary_key=True)
    phase_id                    = Column(Integer, ForeignKey("castle_headlines_phases.id", ondelete="CASCADE"), nullable=False, index=True)
    player_id                   = Column(Integer, ForeignKey("castle_game_players.id", ondelete="CASCADE"), nullable=False)
    headline_card_instance_id   = Column(Integer, ForeignKey("castle_game_card_instances.id"), nullable=False)
    support_card_instance_id    = Column(Integer, ForeignKey("castle_game_card_instances.id"), nullable=False)
    support_cp                  = Column(Integer, nullable=True)  # computed at reveal
    rank                        = Column(Integer, nullable=True)  # 1..4 at reveal
    headline_played             = Column(Boolean, nullable=False, default=False)
    submitted_at                = Column(DateTime(timezone=True), server_default=func.now())

    phase           = relationship("CastleHeadlinesPhase", back_populates="submissions")
    player          = relationship("CastleGamePlayer", foreign_keys=[player_id])
    headline_card   = relationship("CastleGameCardInstance", foreign_keys=[headline_card_instance_id])
    support_card    = relationship("CastleGameCardInstance", foreign_keys=[support_card_instance_id])


class CastleEdictPhase(Base):
    """PIP Edict phase, one per (game, turn). Each major secretly commits ONE
    card as an edict; on reveal they resolve in a fixed order — the two cancel
    cards (Holy Prayer then Witchcraft) first, then the remaining edicts by CP
    (Papacy wins ties)."""
    __tablename__ = "castle_edict_phases"
    __table_args__ = (UniqueConstraint("game_id", "turn_number",
                                       name="uq_castle_edict_phase_game_turn"),)

    id            = Column(Integer, primary_key=True)
    game_id       = Column(Integer, ForeignKey("castle_games.id", ondelete="CASCADE"), nullable=False)
    turn_number   = Column(Integer, nullable=False)
    status        = Column(String(20), nullable=False, default="pending")  # pending | revealed | completed
    # Index into the ordered resolution plan once status='revealed'.
    current_index = Column(Integer, nullable=False, default=0)
    extra_state   = Column(JSON, nullable=False, default=dict)
    created_at    = Column(DateTime(timezone=True), server_default=func.now())
    revealed_at   = Column(DateTime(timezone=True), nullable=True)
    completed_at  = Column(DateTime(timezone=True), nullable=True)

    game        = relationship("CastleGame")
    submissions = relationship(
        "CastleEdictSubmission",
        back_populates="phase",
        cascade="all, delete-orphan",
        order_by="CastleEdictSubmission.id",
    )


class CastleEdictSubmission(Base):
    """A single major's secret edict (one card) during an Edict phase."""
    __tablename__ = "castle_edict_submissions"
    __table_args__ = (UniqueConstraint("phase_id", "player_id",
                                       name="uq_castle_edict_submission_phase_player"),)

    id                = Column(Integer, primary_key=True)
    phase_id          = Column(Integer, ForeignKey("castle_edict_phases.id", ondelete="CASCADE"), nullable=False, index=True)
    player_id         = Column(Integer, ForeignKey("castle_game_players.id", ondelete="CASCADE"), nullable=False)
    card_instance_id  = Column(Integer, ForeignKey("castle_game_card_instances.id"), nullable=False)
    cp                = Column(Integer, nullable=True)   # edict CP at reveal (cancel cards: ignored)
    order_index       = Column(Integer, nullable=True)   # resolution order at reveal (0-based)
    is_cancel         = Column(Boolean, nullable=False, default=False)  # Holy Prayer / Witchcraft
    cancelled         = Column(Boolean, nullable=False, default=False)  # this edict was cancelled
    played            = Column(Boolean, nullable=False, default=False)  # resolved (played or discarded)
    submitted_at      = Column(DateTime(timezone=True), server_default=func.now())

    phase   = relationship("CastleEdictPhase", back_populates="submissions")
    player  = relationship("CastleGamePlayer", foreign_keys=[player_id])
    card    = relationship("CastleGameCardInstance", foreign_keys=[card_instance_id])


# ── Phase 0: deterministic randomness and the command log ────────────────────
# See docs/CASTLE_FASE0_DISENO.md. JSONB on Postgres, JSON elsewhere (SQLite).
_JSONB = JSON().with_variant(JSONB(), "postgresql")
# SQLite only autoincrements an INTEGER PRIMARY KEY, not a BIGINT one.
_BIGID = BigInteger().with_variant(Integer(), "sqlite")


class CastleGameRng(Base):
    """The secret seed of one game, per epoch (castle/rng.py).

    The seed never leaves the server while the epoch is in use: it is not in
    game_variables and no endpoint returns it. Its commitment (sha256 of the
    seed) is published in the journal when the epoch opens, and the seed itself
    when the game ends, so players can check every roll. A game that is reopened
    after it ended continues in a new epoch with a new seed."""
    __tablename__ = "castle_game_rng"
    __table_args__ = (
        UniqueConstraint("game_id", "epoch", name="uq_castle_game_rng_game_epoch"),
    )

    id          = Column(Integer, primary_key=True)
    game_id     = Column(Integer, ForeignKey("castle_games.id", ondelete="CASCADE"), nullable=False)
    epoch       = Column(Integer, nullable=False, default=0)
    seed        = Column(LargeBinary, nullable=False)          # 32 bytes
    commitment  = Column(String(64), nullable=False)           # sha256(seed), hex
    counter     = Column(BigInteger, nullable=False, default=0)
    created_at  = Column(DateTime(timezone=True), server_default=func.now())
    revealed_at = Column(DateTime(timezone=True), nullable=True)


class CastleCommand(Base):
    """One state-changing request on one game (castle/commands.py).

    Unlike castle_action_log (a narrative for people), this is the machine
    record: what was asked, by whom, which random values it consumed and the
    fingerprint of the game state before and after. Written in the same
    transaction as the change itself."""
    __tablename__ = "castle_commands"
    __table_args__ = (
        UniqueConstraint("game_id", "seq", name="uq_castle_commands_game_seq"),
        Index("uq_castle_commands_game_request", "game_id", "request_id", unique=True,
              postgresql_where=text("request_id IS NOT NULL"),
              sqlite_where=text("request_id IS NOT NULL")),
    )

    id            = Column(_BIGID, primary_key=True, autoincrement=True)
    game_id       = Column(Integer, ForeignKey("castle_games.id", ondelete="CASCADE"), nullable=False)
    seq           = Column(Integer, nullable=False)        # 1..n per game, no gaps
    kind          = Column(String(12), nullable=False)     # action|free_edit|moderator|system|admin|read|setup
    verb          = Column(String(80), nullable=False)     # "<router>.<endpoint>"
    http_method   = Column(String(8), nullable=False)
    route         = Column(String(200), nullable=False)    # path template
    # JSON, not JSONB: JSONB reorders the keys of an object, and a route may
    # depend on the order it received them in (TM Spring deployment: the unit
    # classes move in the order given). The replay must send back exactly what
    # the game received (migration 0004).
    args          = Column(JSON, nullable=False, default=dict)
    effect        = Column(_JSONB, nullable=True)          # what changed in game_variables
    actor_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    actor_role    = Column(String(30), nullable=True)
    request_id    = Column(String(64), nullable=True)
    state_version = Column(Integer, nullable=False)
    hash_before   = Column(String(64), nullable=True)
    hash_after    = Column(String(64), nullable=True)
    hash_parts    = Column(_JSONB, nullable=True)          # per-part digests after (fingerprint.parts)
    chain_ok      = Column(Boolean, nullable=True)
    rng_epoch     = Column(Integer, nullable=True)
    rng_from      = Column(BigInteger, nullable=True)
    rng_to        = Column(BigInteger, nullable=True)
    rng_draws     = Column(_JSONB, nullable=True)
    created_rows  = Column(_JSONB, nullable=True)
    log_seq_from  = Column(Integer, nullable=True)
    log_seq_to    = Column(Integer, nullable=True)
    env           = Column(_JSONB, nullable=False, default=dict)
    duration_ms   = Column(Integer, nullable=True)
    created_at    = Column(DateTime(timezone=True), server_default=func.now())


class CastleUndoStep(Base):
    """What turns the state after one command back into the state before it
    (docs/CASTLE_DESHACER_DISENO.md, 3): the moderator's undo. Written by the
    recorder next to the command; never needed by anything else, so it may be
    emptied without touching the history."""
    __tablename__ = "castle_undo_steps"
    __table_args__ = (
        Index("idx_castle_undo_steps_game", "game_id", "command_seq", unique=True),
    )

    id          = Column(_BIGID, primary_key=True, autoincrement=True)
    game_id     = Column(Integer, ForeignKey("castle_games.id", ondelete="CASCADE"), nullable=False)
    command_seq = Column(Integer, nullable=False)   # the command this recipe undoes
    inverse     = Column(_JSONB, nullable=False)
    size        = Column(Integer, nullable=False)   # bytes of the recipe, to measure
    created_at  = Column(DateTime(timezone=True), server_default=func.now())


class CastleWait(Base):
    """One stretch of time the table waited for one faction (castle/waits.py): it
    opens when the faction starts being waited for and closes when it no longer
    is. The moderator's clocks. Not game state: no fingerprint, no undo, no replay."""
    __tablename__ = "castle_waits"
    __table_args__ = (
        Index("idx_castle_waits_game", "game_id", "faction", "started_at"),
    )

    id         = Column(_BIGID, primary_key=True, autoincrement=True)
    game_id    = Column(Integer, ForeignKey("castle_games.id", ondelete="CASCADE"), nullable=False)
    faction    = Column(String(30), nullable=False)
    phase      = Column(String(40), nullable=True)
    what       = Column(String(200), nullable=True)
    turn       = Column(Integer, nullable=True)
    started_at = Column(DateTime(timezone=True), nullable=False)
    ended_at   = Column(DateTime(timezone=True), nullable=True)    # open while still waited for
    reminders   = Column(Integer, nullable=True)                    # sent for this wait (castle/reminders.py)
    reminded_at = Column(DateTime(timezone=True), nullable=True)


class CastleRequestAnswer(Base):
    """A write already done, and what it answered, for the copy a browser sends again on its own
    when the connection is cut (castle/once.py). Kept a day. Not game state: no fingerprint, no
    undo, no replay."""
    __tablename__ = "castle_request_answers"
    __table_args__ = (UniqueConstraint("game_id", "request_key", name="uq_castle_request_answers"),)

    id           = Column(_BIGID, primary_key=True, autoincrement=True)
    game_id      = Column(Integer, ForeignKey("castle_games.id", ondelete="CASCADE"), nullable=False)
    request_key  = Column(String(64), nullable=False)          # sha256 of who, what and the page's id
    status       = Column(Integer, nullable=True)              # empty while the answer is being written
    content_type = Column(String(100), nullable=True)
    body         = Column(LargeBinary, nullable=True)          # zlib
    created_at   = Column(DateTime(timezone=True), nullable=False)


class CastlePlayerPrefs(Base):
    """What one player keeps for one game (castle/prefs.py): which notifications, when to be
    reminded, "away until", and private notes nobody else reads. Not game state: no
    fingerprint, no undo, no replay."""
    __tablename__ = "castle_player_prefs"
    __table_args__ = (UniqueConstraint("game_id", "user_id", name="uq_castle_player_prefs"),)

    id           = Column(Integer, primary_key=True)
    game_id      = Column(Integer, ForeignKey("castle_games.id", ondelete="CASCADE"), nullable=False)
    user_id      = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    notify       = Column(String(8), nullable=True)       # all (also when empty), mine, off
    remind_hours = Column(Integer, nullable=True)         # empty: prefs.REMIND_DEFAULT; 0: never
    email        = Column(Boolean, nullable=True)
    away_until   = Column(Date, nullable=True)
    note         = Column(Text, nullable=True)


class CastleSnapshot(Base):
    """The full fingerprint document of a game at one point of its history:
    before its first recorded command (genesis), at each new turn, or on demand."""
    __tablename__ = "castle_snapshots"
    __table_args__ = (
        Index("idx_castle_snapshots_game", "game_id", "command_seq"),
    )

    id          = Column(_BIGID, primary_key=True, autoincrement=True)
    game_id     = Column(Integer, ForeignKey("castle_games.id", ondelete="CASCADE"), nullable=False)
    command_seq = Column(Integer, nullable=False)   # state AFTER this command (0 = before the first)
    reason      = Column(String(12), nullable=False)  # genesis | turn | manual | resync
    state       = Column(_JSONB, nullable=False)
    state_hash  = Column(String(64), nullable=False)
    created_at  = Column(DateTime(timezone=True), server_default=func.now())


class CastleClientEvent(Base):
    """Something that went wrong where nobody would otherwise see it: a script
    error in a player's browser, a save the browser failed to make (often
    swallowed by the page), a guard the server tripped (an out-of-date tab, a
    save that would have emptied a map). castle/client_events.py; the admin
    and the game's moderator read them (Admin screen, a game's 'Problems')."""
    __tablename__ = "castle_client_events"
    __table_args__ = (
        Index("idx_castle_client_events_game", "game_id", "last_at"),
        Index("idx_castle_client_events_last", "last_at"),
    )

    id             = Column(_BIGID, primary_key=True, autoincrement=True)
    kind           = Column(String(20), nullable=False)    # js_error | write_failed | stale_client | map_guard
    message        = Column(Text, nullable=False)
    user_id        = Column(Integer, nullable=True)
    game_id        = Column(Integer, nullable=True)
    client_version = Column(String(20), nullable=True)
    detail         = Column(_JSONB, nullable=True)
    count          = Column(Integer, nullable=False, default=1)
    first_at       = Column(DateTime(timezone=True), server_default=func.now())
    last_at        = Column(DateTime(timezone=True), server_default=func.now())

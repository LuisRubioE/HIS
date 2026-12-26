from pydantic import computed_field, BaseModel, field_serializer
from typing import Optional, List, Any, Dict
from datetime import datetime


def _scrub_game_variables(gv: Dict[str, Any]) -> Dict[str, Any]:
    """Strip fields whose presence would leak private info to any player who
    inspects the API response. Currently just `pending_witchcraft.no_responses`
    (which would reveal who has declined and, by implication, who might still
    hold TM-062). We replace it with a count so the UI can still show progress."""
    if not isinstance(gv, dict):
        return gv
    if "cos_secret" in gv:
        # Castles of Sand: the initiative bids and the face-down Main Events
        # (games/cos/year.py); each power reads its own at /cos/year/mine
        gv = {k: v for k, v in gv.items() if k != "cos_secret"}
    _tm_private = ("tm_resp_cfg", "tm_esp_private", "tm_window_cfg", "tm_pass_plan", "tm_impulse_gate", "tm_battle_orders",
                   "tm_stolen_cards")
    if any(k in gv for k in _tm_private):
        # TM response-card settings, the Espionage decision and the card-window
        # settings, a pass decided ahead, the battle orders, which cards were taken by piracy: private
        # to their holder (own endpoints)
        gv = {k: v for k, v in gv.items() if k not in _tm_private}
    if isinstance(gv.get("tm_engagement"), dict):
        # an open card window does not say who it waits for (games/tm/windows.py)
        from .games.tm.windows import public
        gv = {**gv, "tm_engagement": public(gv["tm_engagement"])}
    pending = gv.get("pending_witchcraft")
    if isinstance(pending, dict) and ("no_responses" in pending or "waiting" in pending):
        gv = {**gv}
        p = {**pending}
        if "no_responses" in p:
            p["no_responses_count"] = len(p.pop("no_responses") or [])
        p.pop("waiting", None)   # who is being asked stays secret
        gv["pending_witchcraft"] = p
    return gv


class CastleGamePlayerOut(BaseModel):
    id: int
    user_id: int
    user_display_name: Optional[str] = None
    faction: Optional[str] = None
    seat_order: Optional[int] = None
    status: str
    current_vp: int
    cards_next_turn: int
    passed_current_turn: bool = False
    hand_hc: int = 0
    hand_regular: int = 0
    hand_treasures: int = 0
    hand_naval: int = 0
    hand_caravan: int = 0
    extra_state: Dict[str, Any] = {}

    model_config = {"from_attributes": True}


class CastleGameOut(BaseModel):
    id: int
    game_type_code: str
    name: str
    status: str
    created_by_id: int
    current_turn: int
    max_turns: Optional[int] = None
    game_variables: Dict[str, Any] = {}
    created_at: datetime
    last_activity_at: Optional[datetime] = None
    # The lists of games (castle/waits.py of_games): what the table asks of the reader's own
    # seats ({factions, phase, what, since}), and whom it waits for as everybody may see.
    my_wait: Optional[Dict[str, Any]] = None
    waiting_for: Optional[List[str]] = None
    deleted_at: Optional[datetime] = None
    players: List[CastleGamePlayerOut] = []
    # Fingerprint for auto-refresh; only GET /games/{id} fills it in.
    sync_token: Optional[str] = None
    # Changes from THIS save that were rejected because another player had
    # already changed the same thing (first change wins). Only the variables
    # PATCH fills it in; human-readable labels for the notice to the player.
    merge_conflicts: Optional[List[str]] = None

    model_config = {"from_attributes": True}

    @field_serializer("game_variables")
    def _serialize_game_variables(self, v):
        return _scrub_game_variables(v)


class CastlePlayerAssignment(BaseModel):
    faction: str
    user_id: int
    cards_next_turn: int = 0


class CastleGameCreate(BaseModel):
    game_type_code: str
    name: str
    max_turns: Optional[int] = None
    players: List[CastlePlayerAssignment] = []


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
    theme_pref: str = "auto"
    lang_pref: Optional[str] = None      # None: never chosen


class CastleUserOut(BaseModel):
    id: int
    display_name: str

    model_config = {"from_attributes": True}


# ── Cards ─────────────────────────────────────────────────────────────────────

class CastleCardOut(BaseModel):
    id: int
    game_type_code: str
    card_natural_id: str
    name: str
    description: Optional[str] = None
    card_type: Optional[str] = None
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
    aligned_faction: Optional[str] = None

    model_config = {"from_attributes": True}

    @computed_field
    @property
    def automation(self) -> Optional[dict]:
        """TM: how far the server resolves this card (games/tm/events.py REGISTRY), for the mark on the page."""
        if self.game_type_code != "tm":
            return None
        from .games.tm.events import automation
        return automation(self.card_natural_id)


class CastleCardInstanceOut(BaseModel):
    id: int
    game_id: int
    card_id: int
    deck_type: str
    state: str
    held_by_player_id: Optional[int] = None
    loot_container: Optional[int] = None
    turn_entered: int
    # Face-down flag. Only meaningful for IE National Goals: True while the
    # card is still hidden, False once it has been revealed to the table.
    secret: bool = False
    card: CastleCardOut
    # Resolve actions allowed for in_play (active) cards. None when not in_play.
    valid_resolve_actions: Optional[List[str]] = None
    # TM, a player's own hand: what his buttons may offer now ({"ops": why or None,
    # "event": why or None}; None = he may). Absent for the moderator and other games.
    tm_play: Optional[dict] = None
    # IE: the same, only where the order of play is enforced (sequence_db.hand_options).
    ie_play: Optional[dict] = None

    model_config = {"from_attributes": True}


class CastleDeckStateOut(BaseModel):
    deck_type: str
    in_deck: int
    in_hand: int
    discarded: int
    removed: int
    in_play: int
    on_board: int = 0
    on_board_pt: int = 0
    stored_loot: int = 0
    hc_discarded: int = 0


class CastleDrawRequest(BaseModel):
    deck_type: str = "main"


class CastlePlayCardRequest(BaseModel):
    play_type: str          # 'event' | 'ops'
    notes: Optional[str] = None
    # PIP special cards: the client (which has the full map + board state)
    # computes the card's disposition and target and passes them here.
    pip_disposition: Optional[str] = None   # 'discarded' | 'removed' | 'in_play'
    pip_target: Optional[str] = None         # faction this reminder card targets


class CastleImportResult(BaseModel):
    added: int
    updated: int
    errors: List[str]


# ── New in v14 ────────────────────────────────────────────────────────────────

class CastlePlayerReplace(BaseModel):
    new_user_id: int


class CastleVariablesUpdate(BaseModel):
    """Partial update — only provided fields are changed."""
    game_variables: Optional[Dict[str, Any]] = None
    # Per key, the value the client's copy was derived from. When present the
    # server three-way merges (base → mine applied onto the current value)
    # instead of overwriting, so concurrent edits from other players survive.
    # Keys without a base keep the old overwrite behaviour.
    base: Optional[Dict[str, Any]] = None
    vp: Optional[Dict[str, int]] = None           # faction → vp delta or absolute
    vp_absolute: bool = True                       # if True, vp values replace; if False, add
    hand_sizes: Optional[Dict[str, int]] = None    # faction → cards_next_turn


class CastleDiceRequest(BaseModel):
    sides: int = 6      # 2–20
    count: int = 1      # 1–20
    comment: str = ""
    faction: Optional[str] = None  # active faction of the caller (when they control multiple)


class CastleDiceResult(BaseModel):
    sides: int
    count: int
    results: List[int]
    total: int
    comment: str
    log: CastleActionLogOut


class CastleMessageRequest(BaseModel):
    message: str
    faction: Optional[str] = None


class CastleGiveCardRequest(BaseModel):
    to_faction: str
    from_faction: Optional[str] = None       # required when caller plays multiple roles (e.g. moderator)
    random: bool = False                     # if True, pick a random non-home card from hand
    deck_type: Optional[str] = None          # when random=True, restrict to this deck_type
    card_instance_id: Optional[int] = None   # required when random=False
    notes: str = ""                          # optional human comment for the log


class CastleActiveEventResolve(BaseModel):
    action: str            # 'discard' | 'remove'
    notes: Optional[str] = None


# ── New in v15 ────────────────────────────────────────────────────────────────

class CastleRandomDiscardRequest(BaseModel):
    deck_type: str = "main"    # 'main' | 'treasures'
    exclude_mandatory: bool = False   # also skip mandatory (never-discardable) cards


class CastleShowCardRequest(BaseModel):
    to_faction: str
    show_type: str = "card"    # 'card' | 'hand'
    notes: str = ""            # optional human comment for the log


class CastleShowHandPublicRequest(BaseModel):
    """Reveal the whole hand to the whole table (PIP). No target — everyone sees it."""
    notes: str = ""            # optional human comment for the log


class CastleHREPreferenceRequest(BaseModel):
    preference: str            # 'catholic' | 'neutral' | 'protestant'


class CastleShownCardOut(BaseModel):
    id: int
    card_instance_id: int
    card: "CastleCardOut"
    from_faction: Optional[str] = None
    from_display_name: Optional[str] = None
    show_type: str
    turn_number: int
    created_at: datetime

    model_config = {"from_attributes": True}


# ── Special event requests ────────────────────────────────────────────────────

class NostradamusStartRequest(BaseModel):
    instance_id: int


class NostradamusPickRequest(BaseModel):
    card_instance_id: int


class PolishElectionStartRequest(BaseModel):
    instance_id: int


class Tm090RulerFallsIllRequest(BaseModel):
    instance_id: int
    target_faction: str
    notes: str = ""


class PolishElectionSubmitRequest(BaseModel):
    card_instance_id: Optional[int] = None   # None = pass

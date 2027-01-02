from pydantic import computed_field, BaseModel, Field, field_serializer
from typing import Optional, List, Any, Dict
from datetime import datetime


def tm_event_for(ev: Any, viewer=None) -> Any:
    """The card event waiting for its answer, as this reader (his factions) may see it: all of it for
    who answers it and for the moderator. For the rest, not its data, nor the numbers and names of the
    cards it lets choose from (6.3; TM-038: only Spain and France know which cards were shown), nor its
    words for who answers ("private")."""
    viewer = set(viewer or ())
    if not isinstance(ev, dict) or "moderator" in viewer or (ev.get("asks") or ev.get("player")) in viewer:
        return ev
    data = ev.get("data") if isinstance(ev.get("data"), dict) else {}
    ids = {str(x) for x in data.get("ids") or []}              # a form of before "secret": its options are these cards
    ev = {k: v for k, v in ev.items() if k != "data"}
    form = ev.get("form")
    if not isinstance(form, dict):
        return ev

    def field(f):
        if not isinstance(f, dict):
            return f
        if f.get("secret") or any(isinstance(o, dict) and str(o.get("value")) in ids for o in f.get("options") or []):
            f = {**f, "options": []}
        f = {k: v for k, v in f.items() if k != "preset"}          # what he had chosen, not sent yet
        if isinstance(f.get("hand"), dict):
            f = {**f, "hand": {k: v for k, v in f["hand"].items() if k != "only"}}
        return f
    ev["form"] = {**{k: v for k, v in form.items() if k != "private"}, "fields": [field(f) for f in form.get("fields") or []]}
    return ev


def _scrub_tm_ids(gv: Dict[str, Any], viewer=None) -> Dict[str, Any]:
    """TM 6.3: a resource lies face down, a card drawn from a hand is its holder's to see. Their
    instance numbers follow the catalogue and the journal names the cards played, so a number is
    as good as the name (audit, 26 Dec 2026). A settlement says only that it holds a resource
    (True), and an event's form names the cards to choose from only to who answers it (viewer:
    the reader's factions). The moderator reads it all."""
    viewer = set(viewer or ())
    if "moderator" in viewer:
        return gv
    cols = gv.get("colonies")
    if isinstance(cols, dict) and any(isinstance(c, dict) and c.get("resource_id") for c in cols.values()):
        gv = {**gv, "colonies": {n: ({**c, "resource_id": True} if isinstance(c, dict) and c.get("resource_id") else c)
                                 for n, c in cols.items()}}
    res = gv.get("tm_resources")
    if isinstance(res, dict) and "pre" in res:               # the resources each hand held as the Winter began (18.8)
        gv = {**gv, "tm_resources": {k: v for k, v in res.items() if k != "pre"}}
    if gv.get("tm_event"):
        gv = {**gv, "tm_event": tm_event_for(gv["tm_event"], viewer)}
    return gv


def _scrub_game_variables(gv: Dict[str, Any], viewer=None) -> Dict[str, Any]:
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
    _tm_private = ("tm_resp_cfg", "tm_esp_private", "tm_window_cfg", "tm_pass_plan", "tm_plans", "tm_impulse_gate", "tm_battle_orders",
                   "tm_stolen_cards", "tm_cargo_asks",
                   # Imperial Elegy: the event under way may name a card played face down (games/ie/events.py),
                   # and the response settings are their holder's
                   "ie_event", "ie_resp")
    if any(k in gv for k in _tm_private):
        # TM response-card settings, the Espionage decision and the card-window
        # settings, a pass decided ahead, the battle orders, which cards were taken by piracy: private
        # to their holder (own endpoints)
        gv = {k: v for k, v in gv.items() if k not in _tm_private}
    if isinstance(gv.get("tm_engagement"), dict):
        # an open card window does not say who it waits for (games/tm/windows.py)
        from .games.tm.windows import public
        st = public(gv["tm_engagement"], viewer)
        if st.get("step") == "avoid" and st.get("waiting"):
            # whether they may withdraw inside instead (13.4), worked out here: a question asked before says it too
            from .games.tm.engagement import refuge
            st = {**st, "refuge": refuge(gv, st)}
        gv = {**gv, "tm_engagement": st}
    if isinstance(gv.get("tm_undo"), dict):
        # what undoes the last action carries the state before it, the private settings above too
        gv = {**gv, "tm_undo": {k: v for k, v in gv["tm_undo"].items() if k not in ("back", "hash")}}
    pending = gv.get("pending_witchcraft")
    if isinstance(pending, dict) and ("no_responses" in pending or "waiting" in pending):
        gv = {**gv}
        p = {**pending}
        if "no_responses" in p:
            p["no_responses_count"] = len(p.pop("no_responses") or [])
        p.pop("waiting", None)   # who is being asked stays secret
        gv["pending_witchcraft"] = p
    return _scrub_tm_ids(gv, viewer)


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
    # The reader's own factions, for what only some may read (_scrub_tm_ids); never sent. Only
    # GET /games/{id} fills it in: the other answers read as an observer's.
    viewer_factions: Optional[List[str]] = Field(default=None, exclude=True)

    model_config = {"from_attributes": True}

    @computed_field
    @property
    def tm_question(self) -> Optional[Dict[str, Any]]:
        """TM: what has to be answered before anything else is done ({key, who, text}), or null
        (games/tm/open_questions.py; the bar at the top reads the same list). Else the moment for
        response cards the player in turn waits for (key "gate", next: that player; audit 4, CORG-6)."""
        if self.game_type_code != "tm" or not isinstance(self.game_variables, dict):
            return None
        from .games.tm.open_questions import public
        from .deck_engine import tm_gate_question
        return public(self.game_variables, self.current_turn) or tm_gate_question(self.game_variables, self.current_turn or 1)

    @field_serializer("game_variables")
    def _serialize_game_variables(self, v):
        return _scrub_game_variables(v, self.viewer_factions)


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
    tm_as: Optional[str] = None              # TM, a Response card before one's own impulse: 'impulse' | 'response'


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

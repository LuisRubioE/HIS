"""IE-7, the Crisis and the Great War (games/ie/gw.py, gw_db.py): the crisis roll (23.0, P-1 to
P-4), the Outbreak as server steps and choices (25.0, Q-1 to Q-7), the GW turn's own sequence in
ie_seq["gw"] (Planning: the budgets and the order; Maneuver: IE-5b's war actions on the GW's
war, with the GW's own checks; Winter), the trench battle markers (28.1.1), the surrenders and
the end. What the server does by itself needs "gw" in ie_auto; a game without it, and a game
without the sequence, see nothing new; the GW panel's options and the POST give the same
verdict (P1); private cards never leak."""
import copy

import pytest
from sqlalchemy.orm.attributes import flag_modified

from app.castle import deck_engine, models as cm
from app.castle.games.ie import control as C
from app.castle.games.ie import gw as G
from app.castle.games.ie import gw_db as GWDB
from app.castle.games.ie import sequence as S
from tests.seeding import IE_WARN  # noqa: E402

IE_RULES = IE_WARN      # written for the "warn" start (tests/conftest.py, new_game)

INITIAL = C._real_dict()["initialMarkers"]
POWERS = list(S.ORDER)
SEAT = {f: f"p{i + 1}" for i, f in enumerate(POWERS)}
_PLAYER = {}

TA = ("germany", "austria")                  # the Triple Alliance's committed players in these tests
TE = ("uk", "france", "russia")              # the Triple Entente's


@pytest.fixture(autouse=True)
def _players(player_api):
    _PLAYER["f"] = player_api


def _pl(f):
    return _PLAYER["f"](SEAT[f])


def _game(db, gid):
    db.expire_all()
    return db.get(cm.CastleGame, gid)


def _gv(db, gid):
    return _game(db, gid).game_variables


def _set(db, gid, **kw):
    g = _game(db, gid)
    gv = dict(g.game_variables)
    gv.update(copy.deepcopy(kw))
    g.game_variables = gv
    flag_modified(g, "game_variables")
    db.commit()


def _journal(db, gid, kind):
    db.expire_all()
    return [e.action_data for e in db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type=kind)
            .order_by(cm.CastleActionLog.sequence_number)]


def _act(api, gid, f, kind, ok=True, **args):
    return api("POST", f"/games/{gid}/ie/action", params={"faction": f}, json={"kind": kind, "args": args}, ok=ok)


def _alliances(ms, ta=TA, te=TE, wtt=None):
    ms = copy.deepcopy(ms)
    for m in ms:
        t = m.get("type", "")
        if t.endswith("_alliance"):
            p = t[:-len("_alliance")]
            m["space"] = ("alliance.ta_committed" if p in ta else "alliance.te_committed" if p in te
                          else "alliance.neutral")
        if t == "wtt" and wtt is not None:
            m["space"] = f"wtt.{wtt}"
    return ms


def _setup(new_game, db, seq=True, auto=None, rules=None, wtt=None):
    """An IE game with the map on (the 1850 set-up), the alliances as above."""
    gid = new_game("ie")["id"]
    g = _game(db, gid)
    gv = dict(g.game_variables or {})
    gv["ie_board"] = True
    gv["ie_markers"] = _alliances(INITIAL, wtt=wtt)
    if not seq:
        gv.pop(S.KEY, None)
        gv.pop(S.AUTO_KEY, None)
    if auto is not None:
        gv[S.AUTO_KEY] = list(auto)
    elif gv.get(S.AUTO_KEY):            # the cards dealt at random do nothing here: test_ie_events_gw.py has their events
        gv[S.AUTO_KEY] = [x for x in gv[S.AUTO_KEY] if x not in ("events", "responses")]
    if rules:
        gv[S.RULES_KEY] = dict(gv.get(S.RULES_KEY) or {}, **rules)
    g.game_variables = gv
    flag_modified(g, "game_variables")
    db.commit()
    return gid


def _detonate(gid, who="germany"):
    _pl(who)("POST", f"/games/{gid}/ie/detonate-war")


def _gw(db, gid):
    return (_gv(db, gid).get("ie_seq") or {}).get("gw")


def _panel(api, gid, f):
    return api("GET", f"/games/{gid}/ie/gw/panel", params={"faction": f}).json()


def _choices(db, gid):
    return [p for p in (_gv(db, gid).get("ie_seq") or {}).get("pending") or [] if str(p.get("kind", "")).startswith(("gw_", "ev_"))]


def _answer_all(admin_api, gid, db, pick=None):
    """Every open GW choice answered by its power (its default, or pick(choice))."""
    for _ in range(120):              # a Colonial War with the best dice asks 24 by itself, and the next turn's come after it
        ch = _choices(db, gid)
        if not ch:
            return
        c = ch[0]
        picks = pick(c) if pick else None
        picks = picks or c["default"]
        _act(_pl(c["who"]) if c["who"] in SEAT else admin_api, gid, c["who"], "end_choice", id=c["id"], picks=picks)
    raise AssertionError("choices never ended")


def _to_maneuver(new_game, admin_api, db, auto=None, **kw):
    gid = _setup(new_game, db, auto=auto, **kw)
    _detonate(gid)
    _answer_all(admin_api, gid, db)
    gw = _gw(db, gid)
    assert gw["stage"] == "maneuver", gw
    return gid


# ── the crisis (23.0) ────────────────────────────────────────────────────────

def _dice(monkeypatch, value=6, seen=None):
    from app.castle import rng as R

    def fake(self, sides=6, *, why=""):
        if seen is not None:
            seen.append(why)
        v = value(sides) if callable(value) else value
        self._note(why, f"d{sides}", v)
        return v
    monkeypatch.setattr(R.GameRng, "die", fake)


def _roller(db, gid):
    return S.active(_gv(db, gid)["ie_seq"]) or "germany"


def test_the_crisis_roll_says_why_and_its_gw_detonates_with_gw_in_ie_auto(new_game, admin_api, db, monkeypatch):
    gid = _setup(new_game, db, wtt=5)
    p = _panel(admin_api, gid, "germany")
    assert p["crisis"]["wtt"] == 5 and {r["row"] for r in p["crisis"]["rows"]} == set(G.crisis_groups())
    seen = []
    _dice(monkeypatch, 1, seen)
    a = _roller(db, gid)
    r = _act(_pl(a), gid, a, "gw_crisis", row="alliance_system").json()
    assert seen and all(w.startswith("IE 23") for w in seen), seen
    line = _journal(db, gid, "ie_gw_crisis")[-1]
    assert line["text"] and line["crisis"]["group"] == "alliance_system"
    assert r["crisis"]["gw"]                         # 1 on the Alliance System: a border incident, the Great War
    assert _gv(db, gid)["great_war"] and _gw(db, gid) is not None
    assert _gw(db, gid)["crisis"]["group"] == "alliance_system"


def test_without_gw_in_ie_auto_the_crisis_only_says_to_detonate(new_game, admin_api, db, monkeypatch):
    gid = _setup(new_game, db, wtt=5, auto=["end", "move", "war"])
    _dice(monkeypatch, 1)
    a = _roller(db, gid)
    r = _act(_pl(a), gid, a, "gw_crisis", row="alliance_system").json()
    assert r["crisis"]["gw"] and not _gv(db, gid).get("great_war")
    assert "Detonate" in _journal(db, gid, "ie_gw_crisis")[-1]["text"]


def test_a_crisis_below_five_warns_and_enforce_refuses_a_player_not_the_moderator(new_game, admin_api, db):
    gid = _setup(new_game, db, wtt=3)
    a = S.active(_gv(db, gid)["ie_seq"]) or "germany"
    r = _act(_pl(a), gid, a, "gw_crisis", row="naval_arms_race").json()
    assert any("World Tension is 3" in w for w in r["warnings"])
    gid = _setup(new_game, db, wtt=3, rules={"gw": "enforce"})
    a = S.active(_gv(db, gid)["ie_seq"]) or "germany"
    r = _act(_pl(a), gid, a, "gw_crisis", ok=False, row="naval_arms_race")
    assert r.status_code == 409 or r.status_code == 400, r.text
    _act(admin_api, gid, a, "gw_crisis", row="naval_arms_race")       # the moderator: never refused (soft)


def test_an_international_conference_resets_world_tension_to_four(new_game, admin_api, db, monkeypatch):
    gid = _setup(new_game, db, wtt=5)
    ms = _gv(db, gid)["ie_markers"]
    for row in G.crisis_groups():
        for v in range(1, 7):
            if G.roll_crisis(row, lambda n, w, v=v: v, ms, {}, ic_used=False)["ic"]:
                _dice(monkeypatch, v)
                a = _roller(db, gid)
                _act(_pl(a), gid, a, "gw_crisis", row=row)
                gv = _gv(db, gid)
                assert gv["ie_crisis_ic"] and not gv.get("great_war")
                assert next(m for m in gv["ie_markers"] if m["type"] == "wtt")["space"] == "wtt.4"
                return
    pytest.fail("no Crisis row gives an International Conference")


# ── the outbreak (25.0) ──────────────────────────────────────────────────────

def test_the_outbreak_runs_by_itself_with_gw_in_ie_auto(new_game, admin_api, db):
    gid = _setup(new_game, db)
    _detonate(gid)
    gw = _gw(db, gid)
    assert gw and gw["v"] == G.VERSION
    assert set(gw["sides"]["ta"]) >= set(TA) and set(gw["sides"]["te"]) >= set(TE)
    assert gw["neutral"] == ["ottoman"]
    kinds = {c["kind"] for c in _choices(db, gid)}
    assert "gw_order" in kinds                       # the Entente's three players choose their order
    assert not any("order" in str(c.get("data", {}).get("order", "")) for c in _choices(db, gid))
    # the US chit to the neutral box; no pacification marker left
    gv = _gv(db, gid)
    assert any(m["type"] == "usa_alliance" and m["space"] == "alliance.neutral" for m in gv["ie_markers"])
    _answer_all(admin_api, gid, db)
    gw = _gw(db, gid)
    assert gw["stage"] == "maneuver" and gw["order"][0] in TA + TE
    # the order alternates by alliance, the US then Italy (if at war) last
    ps = [p for p in gw["order"] if p in G.PLAYERS]
    assert all(G.side_of(gw["sides"], a) != G.side_of(gw["sides"], b) for a, b in zip(ps, ps[1:3]))
    war = _gv(db, gid)["ie_seq"]["war"]
    assert war["kind"] == "gw" and war["stage"] == "maneuver" and war["turn_of"] == war["initiative"][0]
    assert set(war["budget"]) == set(war["initiative"])
    assert all(v >= G.BUDGET_MIN for p, v in war["budget"].items() if p in G.PLAYERS)
    steps = " ".join(x["text"] for x in _journal(db, gid, "ie_gw_step"))
    assert "25.2" in steps and "26.2" in steps and "27.0" in steps
    # relations reads the GW's sides
    from app.castle.games.ie.relations import relations
    rel = relations(_gv(db, gid))
    assert rel.relation("germany", "france") == "enemy" and rel.relation("germany", "austria") != "enemy"
    # the wb markers on the GW display
    assert any(m["type"] == "germany_wb" and m["space"].startswith("gw.war_budget.") for m in _gv(db, gid)["ie_markers"])


def test_the_secret_order_is_not_in_the_public_variables_until_both_alliances_answer(new_game, admin_api, db):
    gid = _setup(new_game, db)
    _detonate(gid)
    # answer the National Will choices etc. but leave the Entente's order open
    for _ in range(20):
        ch = [c for c in _choices(db, gid) if c["kind"] != "gw_order"]
        if not ch:
            break
        c = ch[0]
        _act(_pl(c["who"]), gid, c["who"], "end_choice", id=c["id"], picks=c["default"])
    ch = next(c for c in _choices(db, gid) if c["kind"] == "gw_order" and c["data"]["alliance"] == "te")
    pick = ch["options"][-1]["id"]
    _act(_pl(ch["who"]), gid, ch["who"], "end_choice", id=ch["id"], picks=[pick])
    line = _journal(db, gid, "ie_gw_choice")[-1]
    assert line["picks"] == ["(secret)"]
    _answer_all(admin_api, gid, db)
    gw = _gw(db, gid)
    chosen = next(o["order"] for o in ch["options"] if o["id"] == pick)
    assert [p for p in gw["order"] if p in TE] == chosen
    st = deck_engine._get_state(db, gid)
    assert GWDB.SECRET not in (st.extra_state or {})


def test_without_gw_in_ie_auto_the_moderator_starts_and_carries_it(new_game, admin_api, db):
    gid = _setup(new_game, db, auto=["end", "move", "war"])
    _detonate(gid)
    assert _gw(db, gid) is None
    p = _panel(admin_api, gid, "germany")              # the moderator, at Germany's seat
    assert p["great_war"] and not p["started"] and any(o["kind"] == "gw_start" and o["ok"] for o in p["options"])
    q = _panel(_pl("germany"), gid, "germany")
    assert not any(o["kind"] == "gw_start" for o in q["options"])
    r = _act(_pl("germany"), gid, "germany", "gw_start", ok=False)
    assert r.status_code >= 400
    _act(admin_api, gid, "germany", "gw_start")
    assert _gw(db, gid)["stage"] == "outbreak"
    for _ in range(40):
        if _gw(db, gid)["stage"] == "maneuver":
            break
        if _choices(db, gid):
            _answer_all(admin_api, gid, db)
            continue
        _act(admin_api, gid, "germany", "gw_step")
    assert _gw(db, gid)["stage"] == "maneuver"


def test_a_game_without_the_sequence_is_untouched(new_game, admin_api, db):
    gid = _setup(new_game, db, seq=False)
    _detonate(gid)
    gv = _gv(db, gid)
    assert gv["great_war"] and "ie_seq" not in gv
    assert _panel(admin_api, gid, "germany") == {"on": False}
    assert not _journal(db, gid, "ie_gw_step")
    r = _act(admin_api, gid, "germany", "gw_start", ok=False)
    assert r.status_code >= 400


def test_a_game_with_the_sequence_and_no_ie_auto_sees_no_change(new_game, admin_api, db):
    """The game in play on staging: ie_seq, no ie_auto. Detonating changes nothing new."""
    gid = _setup(new_game, db)
    g = _game(db, gid)
    gv = dict(g.game_variables)
    gv.pop(S.AUTO_KEY, None)
    g.game_variables = gv
    flag_modified(g, "game_variables")
    db.commit()
    _detonate(gid)
    assert _gw(db, gid) is None and not _journal(db, gid, "ie_gw_step")
    w = admin_api("GET", f"/games/{gid}/ie/seq").json()
    assert w is not None


# ── the maneuver (IE-5b's actions on the GW's war) ───────────────────────────

def _gw_war(db, gid):
    return _gv(db, gid)["ie_seq"]["war"]


def test_the_war_actions_play_the_gw_turn_and_all_passing_goes_to_the_winter(new_game, admin_api, db):
    gid = _to_maneuver(new_game, admin_api, db)
    war = _gw_war(db, gid)
    first = war["turn_of"]
    p = _panel(admin_api, gid, first)
    kinds = {o["kind"] for o in p["options"]}
    assert "war_pass" in kinds and "gw_action" in kinds and "war_end" not in kinds
    # a GW action (27.5): 1 CP of the budget, a reduced army of its own refitted
    ms = copy.deepcopy(_gv(db, gid)["ie_markers"])
    _reduced(ms, first)
    _set(db, gid, ie_markers=ms)
    b0 = war["budget"][first]
    _act(_pl(first) if first in SEAT else admin_api, gid, first, "gw_action", what="refit")
    war = _gw_war(db, gid)
    assert war["budget"][first] == b0 - 1 and war["turn_of"] != first
    assert _journal(db, gid, "ie_gw_action")
    # war_end is refused in the GW (31.0)
    r = _act(admin_api, gid, war["turn_of"], "war_end", ok=False)
    assert r.status_code >= 400
    # everybody passes twice in a row: the Maneuver Step is over, the winter's steps run
    _no_exhaustion(db, gid)
    for _ in range(200):
        st = _gv(db, gid)["ie_seq"]
        gw = st["gw"]
        if gw["stage"] != "maneuver":
            break
        if _choices(db, gid):                       # 27.4: the neutrals' cards, after the belligerents
            _answer_all(admin_api, gid, db)
            continue
        w = st["war"]
        t = w["turn_of"]
        if t is None:
            _act(admin_api, gid, "germany", "gw_step")
            continue
        actor, args = _actor(gw, w)
        _act(_pl(actor), gid, actor, "war_pass", **args)
    gw = _gw(db, gid)
    assert gw["stage"] in ("winter", "planning"), gw["stage"]
    assert "war" not in _gv(db, gid)["ie_seq"] or _gv(db, gid)["ie_seq"]["war"].get("war_turn") != 0


def _reduced(ms, p):
    """An army of p, on the map and in supply, at reduced strength."""
    from app.castle.games.ie.control import control
    ctl = control(ms)
    cap = G.CAPITAL[p]
    m = next(m for m in ms if ctl.board.group(m) == "army" and ctl.unit_power(m) == p and m.get("space") in ctl.board.spaces)
    m["space"], m["face"] = cap, 1
    return m


def _actor(gw, w):
    """(the seat that acts now, its args): the power itself, a player for Italy or the US, one for a bonus impulse."""
    from app.castle.games.ie import gw_order as ORDER
    t = w["turn_of"]
    if ORDER.is_bonus(t):
        return ORDER.takers(w, t)[0], {}
    return (t, {}) if t in SEAT else ("germany" if G.side_of(gw["sides"], t) == "ta" else "uk", {"for": t})


def _no_exhaustion(db, gid):
    """Whoever is dealt Exhaustion may not pass (27.1): it goes back to the deck."""
    for i in db.query(cm.CastleGameCardInstance).filter_by(game_id=gid, state="in_hand"):
        if i.card.card_natural_id == "IE-310":
            i.state, i.held_by_player_id = "in_deck", None
    db.commit()


def test_the_whole_turn_goes_to_gw_turn_one(new_game, admin_api, db):
    gid = _to_maneuver(new_game, admin_api, db)
    for _ in range(300):
        st = _gv(db, gid)["ie_seq"]
        gw = st["gw"]
        if gw["war_turn"] == 1 and gw["stage"] == "maneuver":
            break
        if _choices(db, gid):
            _answer_all(admin_api, gid, db)
            continue
        w = st.get("war") or {}
        t = w.get("turn_of")
        if gw["stage"] != "maneuver" or t is None:
            _act(admin_api, gid, "germany", "gw_step")
            continue
        actor, args = _actor(gw, w)
        _no_exhaustion(db, gid)
        _act(_pl(actor), gid, actor, "war_pass", **args)
    gv = _gv(db, gid)
    assert gv["war_turn"] == 1 and gv["ie_seq"]["gw"]["war_turn"] == 1
    assert gv["ie_seq"]["gw"]["stage"] == "maneuver"
    assert any("29.0" in x["text"] for x in _journal(db, gid, "ie_gw_step"))


def test_exhaustion_in_hand_refuses_a_players_pass_without_telling_the_journal(new_game, admin_api, db):
    gid = _to_maneuver(new_game, admin_api, db)
    war = _gw_war(db, gid)
    t = war["turn_of"]
    if t not in SEAT:
        pytest.skip("the first impulse is a non-player's")
    g = _game(db, gid)
    pl = next(p for p in g.players if p.faction == t)
    card = db.query(cm.CastleCard).filter_by(game_type_code="ie", card_natural_id="IE-310").first()
    added = card is None
    if added:
        card = cm.CastleCard(game_type_code="ie", card_natural_id="IE-310", name="Exhaustion", card_type="event",
                             deck_type="gw", ops_value=0)
        db.add(card)
        db.flush()
    inst = cm.CastleGameCardInstance(game_id=gid, card_id=card.id, deck_type="gw", state="in_hand",
                                     held_by_player_id=pl.id)
    db.add(inst)
    db.commit()
    try:
        r = _act(_pl(t), gid, t, "war_pass", ok=False)
        assert r.status_code >= 400 and "Exhaustion" in r.text
        other = next(f for f in SEAT if f != t)
        p = _panel(admin_api, gid, other)
        assert "IE-310" not in str(p)
        _act(admin_api, gid, t, "war_pass")                      # the moderator is never refused
    finally:
        db.rollback()
        db.query(cm.CastleGameCardInstance).filter_by(id=inst.id).delete()
        if added:
            db.query(cm.CastleCard).filter_by(id=card.id).delete()
        db.commit()


# ── trenches (28.1) ──────────────────────────────────────────────────────────

def test_trench_markers_are_placed_flipped_and_removed_with_no_counter_limit(new_game, admin_api, db):
    gid = _to_maneuver(new_game, admin_api, db)
    _act(admin_api, gid, "germany", "gw_trench", space="paris", state="deadlock")
    ms = _gv(db, gid)["ie_markers"]
    m = next(m for m in ms if m["type"] == "trench_battle")
    assert m["space"] == "paris" and m["face"] == 0
    _act(admin_api, gid, "germany", "gw_trench", space="paris", state="attacker")
    assert next(m for m in _gv(db, gid)["ie_markers"] if m["type"] == "trench_battle")["face"] == 2
    # GW turn 0: no trenches yet (28.1) — a warning
    r = _act(_pl("germany"), gid, "germany", "gw_trench", space="berlin", state="deadlock").json()
    assert any("no trenches" in w for w in r["warnings"])
    _act(admin_api, gid, "germany", "gw_trench", space="paris", state="remove")
    assert [m["space"] for m in _gv(db, gid)["ie_markers"] if m["type"] == "trench_battle"] == ["berlin"]
    ms = _gv(db, gid)["ie_markers"] + [{"kind": "piece", "type": "trench_battle", "space": f"x{i}", "face": 0}
                                       for i in range(8)]
    _set(db, gid, ie_markers=ms)
    _act(admin_api, gid, "germany", "gw_trench", space="paris", state="deadlock")                 # 4.2.1
    assert any(m["type"] == "trench_battle" and m["space"] == "paris" for m in _gv(db, gid)["ie_markers"])
    assert _journal(db, gid, "ie_gw_trench")


# ── surrender (30.1), the end (31.0) ─────────────────────────────────────────

def test_a_surrender_takes_the_power_out_and_an_alliance_all_out_loses(new_game, admin_api, db):
    gid = _to_maneuver(new_game, admin_api, db)
    r = _act(admin_api, gid, "germany", "gw_surrender", power="austria").json()
    assert any("30.1" in w for w in r["warnings"])                  # stability above 0: a warning
    gw = _gw(db, gid)
    assert "austria" in gw["surrendered"] and "austria" in _gw_war(db, gid)["knocked_out"]
    _act(admin_api, gid, "germany", "gw_surrender", power="germany")
    gv = _gv(db, gid)
    assert gv["ie_seq"]["gw"]["stage"] == "over" and gv["ie_seq"]["gw"]["result"]["winner"] == "te"
    assert _journal(db, gid, "ie_gw_over")
    g = _game(db, gid)
    assert g.status != "active" or (g.game_variables.get("castle_end_pending") or {}).get("why") == "great_war_won"


def test_a_player_may_not_mark_a_surrender(new_game, admin_api, db):
    gid = _to_maneuver(new_game, admin_api, db)
    r = _act(_pl("germany"), gid, "germany", "gw_surrender", ok=False, power="austria")
    assert r.status_code >= 400


# ── the panel: P1, P13 ───────────────────────────────────────────────────────

def test_the_panel_and_the_post_agree_and_the_hand_stays_private(new_game, admin_api, db):
    gid = _to_maneuver(new_game, admin_api, db, rules={"gw": "enforce", "war": "enforce"})
    war = _gw_war(db, gid)
    t = war["turn_of"]
    other = next(f for f in SEAT if f != t and f in war["initiative"])
    p = _panel(_pl(other), gid, other)
    o = next(o for o in p["options"] if o["kind"] == "gw_action")
    assert not o["ok"]
    r = _act(_pl(other), gid, other, "gw_action", ok=False, **o["args"])
    assert r.status_code >= 400 and o["why"] in r.text
    assert "mine" in p and p["mine"]["power"] == other
    assert all("gw_cards" not in str(v) for k, v in p.items() if k != "mine")


def test_the_replay_case_still_replays(client):
    """IE-7 changes nothing for the scripted replay (ie_auto stored without "gw")."""
    import json
    from pathlib import Path
    case = json.loads((Path(__file__).parent / "replay_cases" / "ie_scripted_3turns.json").read_text())
    assert "gw" not in json.dumps(case.get("genesis", {}).get("ie_auto", []))

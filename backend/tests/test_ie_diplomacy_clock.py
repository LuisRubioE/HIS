"""IE's Diplomacy Phase and the moderator's clocks (design section 11; games/ie/negotiation.py,
games/ie/wait_who.py): the announcements in turn order behind the same Ready gate as TM's
(11.1), the elapsed negotiation time shown to the moderator (B-8, never cut), and whom the
clocks charge in each stage (impulses, the End Phase's and the war's choices, a battle open,
the Great War). A game without the gate, or without the sequence, plays as before."""
import copy
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from sqlalchemy.orm.attributes import flag_modified

from app.castle import models as cm
from app.castle import waits
from app.castle.games.ie import negotiation as NEG
from app.castle.games.ie import sequence as S

POWERS = list(S.ORDER)
SEAT = {f: f"p{i + 1}" for i, f in enumerate(POWERS)}
_P = {}


@pytest.fixture(autouse=True)
def _players(player_api):
    _P["f"] = player_api


def _pl(f):
    return _P["f"](SEAT[f])


def _b(gid):
    return f"/games/{gid}/diplomacy"


def _gv(db, gid):
    db.expire_all()
    return db.get(cm.CastleGame, gid).game_variables


def _set(db, gid, **kw):
    db.expire_all()
    g = db.get(cm.CastleGame, gid)
    gv = dict(g.game_variables)
    gv.update(copy.deepcopy(kw))
    for k, v in kw.items():
        if v is None:
            gv.pop(k, None)
    g.game_variables = gv
    flag_modified(g, "game_variables")
    db.commit()


def _waiting(admin_api, gid):
    return admin_api("GET", f"/games/{gid}/ie/seq").json()["waiting"]


def _open_waits(db, gid):
    db.expire_all()
    return sorted(w.faction for w in db.query(cm.CastleWait).filter_by(game_id=gid, ended_at=None))


def _kinds(db, gid):
    db.expire_all()
    return [e.action_type for e in db.query(cm.CastleActionLog).filter_by(game_id=gid).order_by(cm.CastleActionLog.id)]


def _ready_all_but(gid, last="germany"):
    out = None
    for f in POWERS:
        if f != last:
            out = _pl(f)("POST", f"{_b(gid)}/ready", json={"faction": f}).json()
    return out


# ── the Ready gate ───────────────────────────────────────────────────────────

def test_a_new_game_holds_the_announcements_until_all_but_one_are_ready(new_game, admin_api, db):
    gid = new_game("ie", ie_ready_gate=True)["id"]
    assert _gv(db, gid)[NEG.SETTING] is True
    n = admin_api("GET", f"{_b(gid)}/negotiation").json()
    assert n["enabled"] and n["available"] and not n["over"] and n["needed"] == 5 and n["order"] == POWERS
    # the table waits for every player still negotiating, not for the first announcer alone
    w = _waiting(admin_api, gid)
    assert w["phase"] == "Diplomacy Phase" and w["who"] == POWERS and w["what"].startswith(NEG.WHAT)
    r = _pl("germany")("POST", f"{_b(gid)}/end-round", ok=False)
    assert r.status_code == 409 and "0 of 5" in r.json()["detail"]
    assert _pl("uk")("POST", f"{_b(gid)}/ready", json={"faction": "france"}, ok=False).status_code == 403
    _pl("uk")("POST", f"{_b(gid)}/ready", json={"faction": "uk"})
    _pl("uk")("POST", f"{_b(gid)}/ready", json={"faction": "uk", "ready": False})           # taken back
    assert _waiting(admin_api, gid)["who"] == POWERS
    _pl("france")("POST", f"{_b(gid)}/ready", json={"faction": "france"})
    w = _waiting(admin_api, gid)
    assert "france" not in w["who"] and "1 of 5" in w["what"]
    assert _open_waits(db, gid) == sorted(f for f in POWERS if f != "france")
    out = _ready_all_but(gid)
    assert out["over"] and out["ready"] == [f for f in POWERS if f != "germany"]
    # the announcements begin, in turn order (11.1): the table waits for Germany
    w = _waiting(admin_api, gid)
    assert w["who"] == ["germany"] and "announces" in w["what"]
    assert _open_waits(db, gid) == ["germany"]
    _pl("germany")("POST", f"{_b(gid)}/end-round")
    assert _waiting(admin_api, gid)["who"] == ["uk"]
    assert _pl("uk")("POST", f"{_b(gid)}/ready", json={"faction": "uk"}, ok=False).status_code == 409
    k = _kinds(db, gid)
    assert k.count("ie_negotiation_ready") == 8 and k.count("ie_negotiation_over") == 1


def test_the_moderator_is_never_held_and_ends_or_switches_the_gate(new_game, admin_api, db):
    gid = new_game("ie", ie_ready_gate=True)["id"]
    admin_api("POST", f"{_b(gid)}/end-round", params={"faction": "germany"})           # acting for Germany
    assert _pl("uk")("POST", f"{_b(gid)}/negotiation", json={"end": True}, ok=False).status_code == 403
    admin_api("POST", f"{_b(gid)}/negotiation", json={"end": True})
    _pl("uk")("POST", f"{_b(gid)}/end-round")
    out = admin_api("POST", f"{_b(gid)}/negotiation", json={"on": False}).json()
    assert out["enabled"] is False
    k = _kinds(db, gid)
    assert "ie_negotiation_over" in k and "ie_negotiation_gate" in k


def test_a_game_with_the_sequence_and_no_gate_plays_as_before(new_game, admin_api, db):
    """The staging game had the sequence before the gate and before ie_auto: no setting,
    nothing held, nothing done by itself."""
    gid = new_game("ie", ie_ready_gate=True)["id"]
    _set(db, gid, ie_auto=[], **{NEG.SETTING: None})
    assert admin_api("GET", f"{_b(gid)}/negotiation").json()["enabled"] is False
    admin_api("GET", _b(gid))                                          # the page opens the Diplomacy
    assert _waiting(admin_api, gid)["who"] == ["germany"]
    _pl("germany")("POST", f"{_b(gid)}/end-round")
    assert _waiting(admin_api, gid)["who"] == ["uk"]
    gv = _gv(db, gid)
    assert NEG.KEY not in gv and NEG.SETTING not in gv and gv["ie_auto"] == []
    assert not [k for k in _kinds(db, gid) if k.startswith("ie_negotiation")]


def test_a_game_without_the_sequence_has_no_gate(new_game, admin_api, db):
    gid = new_game("ie", ie_ready_gate=True)["id"]
    _set(db, gid, ie_seq=None)
    n = admin_api("GET", f"{_b(gid)}/negotiation").json()
    assert n["available"] is False and n["enabled"] is False
    assert _pl("uk")("POST", f"{_b(gid)}/ready", json={"faction": "uk"}, ok=False).status_code == 400
    assert admin_api("POST", f"{_b(gid)}/negotiation", json={"on": True}, ok=False).status_code == 400
    _pl("germany")("POST", f"{_b(gid)}/end-round")                     # as today
    assert waits.waiting_now(db, db.get(cm.CastleGame, gid)) is None
    assert not [k for k in _kinds(db, gid) if k.startswith("ie_negotiation")]


def test_switching_the_sequence_on_brings_the_gate_and_spares_announcements_under_way(new_game, admin_api, db):
    gid = new_game("ie", ie_ready_gate=True)["id"]
    _set(db, gid, ie_seq=None, **{NEG.SETTING: None})
    _pl("germany")("POST", f"{_b(gid)}/end-round")                     # the announcements are under way
    admin_api("POST", f"/games/{gid}/ie/seq/switch", json={"on": True})
    gv = _gv(db, gid)
    assert gv[NEG.SETTING] is True and gv[NEG.KEY]["over"] is True    # this turn: nothing held
    assert _waiting(admin_api, gid)["who"] == ["uk"]
    _pl("uk")("POST", f"{_b(gid)}/end-round")


def test_the_audit_bot_plays_the_gate(client, users, monkeypatch):
    """The audit bot (tests/ie_audit.py) plays the Diplomacy through the gate: an announcement
    refused while the players negotiate, the clocks on the players not Ready, then Germany's."""
    import random
    from tests import ie_audit
    seat = {f: f"p{i + 1}" for i, f in enumerate(POWERS)}

    def api(who, method, path, **kw):
        return client.request(method, f"/api/castle{path}", headers={"Authorization": f"Bearer {users[who]['token']}"}, **kw)

    monkeypatch.setenv("CASTLE_IE_READY_GATE", "on")       # as a real game is born (conftest: off)
    gid = ie_audit.new_game(api, users, seat, name="ie gate audit")
    findings: list = []
    stats = ie_audit.play(api, gid, 1, random.Random(3), findings, seat)
    assert findings == [], findings
    assert stats.get("negotiations") == 1 and stats.get("negotiation_probes") == 1


# ── B-8: the negotiation's elapsed time, next to the moderator's clocks ──────

def test_the_moderator_sees_the_negotiation_time_and_nothing_is_cut(new_game, admin_api, db):
    gid = new_game("ie", ie_ready_gate=True)["id"]
    _pl("uk")("POST", f"{_b(gid)}/ready", json={"faction": "uk"})
    # twelve minutes of negotiation: past the designer's ten, and nothing is cut
    for w in db.query(cm.CastleWait).filter_by(game_id=gid, ended_at=None):
        w.started_at = datetime.now(timezone.utc) - timedelta(minutes=12)
    db.commit()
    c = admin_api("GET", f"/games/{gid}/moderator/clocks").json()
    ng = c["negotiation"]
    assert ng["kind"] == "negotiation" and ng["running"] and ng["gate"] and ng["turn"] == 1
    assert ng["seconds"] >= 720 and ng["suggested"] == 600
    assert _gv(db, gid)["ie_seq"]["phase"] == "diplomacy"
    _ready_all_but(gid)
    c = admin_api("GET", f"/games/{gid}/moderator/clocks").json()
    assert c["negotiation"]["running"] is False and c["negotiation"]["seconds"] >= 715   # the journal's second
    assert [x["faction"] for x in c["current"]] == ["germany"]
    assert _pl("uk")("GET", f"/games/{gid}/moderator/clocks", ok=False).status_code == 403


def test_without_the_gate_the_whole_diplomacy_is_timed(new_game, admin_api, db):
    gid = new_game("ie")["id"]                                         # the gate off (conftest)
    _pl("germany")("POST", f"{_b(gid)}/end-round")
    ng = admin_api("GET", f"/games/{gid}/moderator/clocks").json()["negotiation"]
    assert ng["kind"] == "diplomacy" and ng["running"] and ng["gate"] is False


def test_the_clocks_of_a_tm_game_have_no_negotiation_line(new_game, admin_api):
    gid = new_game("tm")["id"]
    assert "negotiation" not in admin_api("GET", f"/games/{gid}/moderator/clocks").json()


def test_elapsed_reads_only_the_rows_of_this_turns_diplomacy():
    t0 = datetime(2026, 12, 22, 20, 0, tzinfo=timezone.utc)
    at = lambda x: t0 + timedelta(seconds=x)
    R = lambda f, what, a, b=None, turn=2, phase=NEG.PHASE: SimpleNamespace(
        faction=f, what=what, turn=turn, phase=phase, started_at=at(a), ended_at=None if b is None else at(b))
    rows = [R("uk", NEG.WHAT + " (0 of 5 ready, 11.1)", 0, 300), R("france", NEG.WHAT, 0, 420),
            R("germany", NEG.WHAT, 0),                       # its row runs on into its announcement
            R("uk", NEG.WHAT, -500, 9999, turn=1), R("russia", "x", -50, 9999, phase="Action Phase")]
    e = NEG.elapsed(rows, 2, at(1000), True, ended=at(420))             # Ready at 420 s
    assert e["seconds"] == 420 and not e["running"] and e["kind"] == "negotiation"
    e = NEG.elapsed(rows, 2, at(1000), True)                            # still negotiating
    assert e["running"] and e["seconds"] == 1000
    e = NEG.elapsed(rows, 2, at(1000), False)                           # no gate: the whole Diplomacy
    assert e["kind"] == "diplomacy" and e["running"] and e["seconds"] == 1000
    e = NEG.elapsed(rows[:2], 2, at(1000), False)
    assert not e["running"] and e["seconds"] == 420
    assert NEG.elapsed(rows, 3, at(0), True) is None and NEG.elapsed([], 2, at(0), True) is None


# ── whom each stage waits for (section 11) ───────────────────────────────────

def _action_game(new_game, admin_api, db):
    gid = new_game("ie")["id"]
    for _ in range(20):
        d = admin_api("GET", _b(gid)).json()
        if d.get("status") != "active":
            break
        _pl(d["current_proposer_faction"])("POST", f"{_b(gid)}/end-round")
    for f in POWERS:
        m = admin_api("GET", f"/games/{gid}/ie/impulse/menu", params={"faction": f}).json()
        o = next((o for o in m["options"] if o["kind"] == "home_card"), None)
        if o:
            admin_api("POST", f"/games/{gid}/ie/action", params={"faction": f}, json={"kind": o["kind"], "args": o["args"]})
    return gid


def test_an_open_land_battle_waits_for_the_side_whose_step_it_is(new_game, admin_api, db):
    gid = _action_game(new_game, admin_api, db)
    assert _waiting(admin_api, gid)["who"] == ["germany"]
    b = {"att": "westphalia", "dfn": "lorraine", "attacker": "germany", "main_defender": "france", "def_choices": [],
         "step": "def", "turn": 1, "decl": {}}
    _set(db, gid, ie_battle=b)
    w = _waiting(admin_api, gid)
    assert w["who"] == ["france"] and "land battle" in w["what"]
    _set(db, gid, ie_battle=dict(b, step="att"))
    assert _waiting(admin_api, gid)["who"] == ["germany"]
    _set(db, gid, ie_battle=dict(b, main_defender="belgium"))         # an independent minor: the server's, the moderator's
    assert _waiting(admin_api, gid)["who"] == ["moderator"]
    _set(db, gid, ie_battle=None, ie_naval={"space": "north_sea", "attacker": "uk", "against": ["germany"],
                                           "step": "intercept", "waiting": "germany"})
    w = _waiting(admin_api, gid)
    assert w["who"] == ["germany"] and "naval battle" in w["what"]


def test_a_choice_of_a_power_nobody_plays_is_the_moderators(new_game, admin_api, db):
    gid = _action_game(new_game, admin_api, db)
    st = copy.deepcopy(_gv(db, gid)["ie_seq"])
    st["pending"] = [{"what": "choice", "id": "x1", "who": "italy", "kind": "war_italy", "msg": "Italy's choice",
                      "options": [{"id": "a", "label": "a"}], "pick": 1, "default": ["a"]}]
    _set(db, gid, ie_seq=st)
    assert _waiting(admin_api, gid)["who"] == ["moderator"]
    st["pending"].append(dict(st["pending"][0], id="x2", who="austria", msg="Austria's"))
    _set(db, gid, ie_seq=st)
    assert _waiting(admin_api, gid)["who"] == ["austria", "moderator"]


def test_the_great_war_begun_and_not_started_waits_for_the_moderator(new_game, admin_api, db):
    gid = _action_game(new_game, admin_api, db)
    _set(db, gid, great_war=True)
    g = db.get(cm.CastleGame, gid)
    w = waits.waiting_now(db, g)
    assert w["who"] == ["moderator"] and "Great War" in w["what"]


def test_every_stage_of_the_audit_names_someone_who_can_act(client, users, monkeypatch):
    """Wars and their battles, the End Phase's choices and the Great War, played by the audit
    bot: its invariants say the table always waits for someone, and for the power whose war
    impulse or battle step it is."""
    import hashlib
    import itertools
    import random
    from app.castle import rng
    from tests import ie_audit
    n = itertools.count()           # the game's dice too: with others the bots may never go to war
    monkeypatch.setattr(rng, "new_seed", lambda: hashlib.sha256(f"ie clocks/{next(n)}".encode()).digest())
    seat = {f: f"p{i + 1}" for i, f in enumerate(POWERS)}

    def api(who, method, path, **kw):
        return client.request(method, f"/api/castle{path}", headers={"Authorization": f"Bearer {users[who]['token']}"}, **kw)

    gid = ie_audit.new_game(api, users, seat, name="ie clocks audit")
    findings: list = []
    stats = ie_audit.play(api, gid, 2, random.Random(11), findings, seat, war_rate=0.4)
    assert findings == [], findings
    assert stats.get("wars", 0) >= 1, stats

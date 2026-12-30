"""From assisted to enforced (23 Dec 2026; docs/CASTLE_IE_REGLAS_DISENO.md, "De asistido a
exige"): a new IE game, or one whose moderator switches the sequence on from now, stores the
groups order, cp, influence, build, move and war in "enforce" (vp and gw as they were); only the
unequivocal rules are refused, never for the moderator, and a reading (sequence.problem
reading=True) only warns, even in "enforce". The games under way keep the rules they stored: one
with ie_rules stored, and one with the sequence but no ie_rules, read "warn" as before. Every
refusal of an enforced rule tells the player the way round it (P9). The moderator's panel counts
the readings per group (sequence.READINGS), counted again here from the code."""
import ast
import collections
import copy
import pathlib

from sqlalchemy.orm.attributes import flag_modified

from app.castle import models as cm
from app.castle.games.ie import sequence as S

POWERS = list(S.ORDER)
SEAT = {f: f"p{i + 1}" for i, f in enumerate(POWERS)}
IE_DIR = pathlib.Path(S.__file__).parent
OLD_STORED = {"order": "warn", "cp": "warn", "build": "warn", "saved_card": "extra"}   # what games stored before


# ── pure ─────────────────────────────────────────────────────────────────────

def test_the_new_rules_and_how_an_older_game_reads_its_own():
    assert S.NEW_RULES == {"order": "enforce", "cp": "enforce", "influence": "enforce", "build": "enforce",
                           "move": "enforce", "war": "enforce", "saved_card": "extra"}
    gv = {"ie_rules": dict(S.NEW_RULES)}
    assert S.mode(gv, "vp") == "warn" and S.mode(gv, "gw") == "warn"        # vp and gw as they were
    # a game that stored the old defaults, and one with no ie_rules at all: "warn" everywhere, as before
    for older in ({"ie_rules": dict(OLD_STORED)}, {"ie_seq": S.fresh(1, "action")}):
        assert all(S.mode(older, g) == "warn" for g in S.GROUPS), older
    assert S.DEFAULT_RULES == OLD_STORED


def test_judge_refuses_the_unequivocal_and_only_notes_a_reading():
    plain = S.problem("4.3", "order", "Not yours")
    reading = S.problem("IE-R11", "order", "Not settled", reading=True)
    hard = S.problem("12.0", "order", "No impulse", hard=True, reading=True)
    assert "reading" not in plain and reading["reading"] is True and "reading" not in hard
    enforce = {"ie_rules": {"order": "enforce"}}
    why, w = S.judge([plain, reading], enforce)
    assert why == "Not yours" + S.ENFORCED_TAIL and w == ["Not settled"]
    assert S.judge([reading], enforce) == (None, ["Not settled"])                 # a reading never refused
    assert S.judge([plain, reading], enforce, moderator=True) == (None, ["Not yours", "Not settled"])
    assert S.judge([reading], {"ie_rules": {"order": "warn"}}) == (None, ["Not settled"])
    assert S.judge([plain, reading], {"ie_rules": {"order": "off"}}) == (None, [])  # off: nothing at all
    assert S.judge([hard], {"ie_rules": {"order": "off"}}, moderator=True) == ("No impulse", [])
    # a consequence (P3) is noted in any mode but off
    assert S.notes([plain, reading], enforce) == ["Not yours", "Not settled"]
    assert S.notes([plain], {"ie_rules": {"order": "off"}}) == []


def _scan() -> dict:
    """{group: Counter(soft=, reading=)} from the code: every call that builds a soft problem
    (sequence.problem, war.problem, and each module's _soft / _p helper)."""
    out = collections.defaultdict(collections.Counter)
    for f in sorted(IE_DIR.glob("*.py")):
        tree = ast.parse(f.read_text())
        group = next((n.value.value for n in tree.body if isinstance(n, ast.Assign) and isinstance(n.value, ast.Constant)
                      and any(isinstance(t, ast.Name) and t.id == "GROUP" for t in n.targets)), None)
        helpers = {n.name for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name in ("_soft", "_p")}
        for n in ast.walk(tree):
            if not isinstance(n, ast.Call):
                continue
            fn, kw = n.func, {k.arg: k.value for k in n.keywords}
            name = fn.attr if isinstance(fn, ast.Attribute) else getattr(fn, "id", None)
            owner = fn.value.id if isinstance(fn, ast.Attribute) and isinstance(fn.value, ast.Name) else None
            if any(isinstance(a, ast.Name) and a.id == "msg" for a in n.args):
                continue                                         # the helpers' own bodies
            if name == "problem" and (owner == "SEQ" or (owner is None and f.name == "sequence.py")):
                hard = n.args[3] if len(n.args) > 3 else kw.get("hard")
                g = n.args[1]
                g = g.value if isinstance(g, ast.Constant) else (group if getattr(g, "id", "") == "GROUP" else None)
            elif name == "problem" and (owner == "WAR" or (owner is None and f.name == "war.py")):
                hard, g = (n.args[2] if len(n.args) > 2 else kw.get("hard")), "war"
            elif name in helpers and owner is None:
                hard, g = None, kw.get("group") or (n.args[2] if len(n.args) > 2 else None)
                g = group if g is None or getattr(g, "id", "") == "GROUP" else (g.value if isinstance(g, ast.Constant) else None)
            else:
                continue
            if hard is not None and not (isinstance(hard, ast.Constant) and hard.value is False):
                continue
            if g is None:
                continue                                         # a group passed in (national.india_problems)
            r = kw.get("reading")
            out[g]["soft"] += 1
            out[g]["reading"] += 0 if r is None or (isinstance(r, ast.Constant) and r.value is False) else 1
    return out


def test_the_panels_count_of_readings_is_the_codes():
    found = _scan()
    assert {g: (c["reading"], c["soft"]) for g, c in found.items()} == S.READINGS
    assert S.READINGS["order"][0] == 0 and all(S.READINGS[g][0] < S.READINGS[g][1] for g in S.READINGS)


# ── through the API ──────────────────────────────────────────────────────────

def _seq(admin_api, gid):
    return admin_api("GET", f"/games/{gid}/ie/seq").json()


def _finish_diplomacy(admin_api, player_api, gid):
    for _ in range(20):
        d = admin_api("GET", f"/games/{gid}/diplomacy").json()
        if d.get("status") != "active":
            return
        player_api(SEAT[d["current_proposer_faction"]])("POST", f"/games/{gid}/diplomacy/end-round")


def _act(api, gid, f, kind, ok=True, **args):
    return api("POST", f"/games/{gid}/ie/action", params={"faction": f}, json={"kind": kind, "args": args}, ok=ok)


def _by_hand(db, gid, *what):
    """This game without the cards' own events ("events") or the response cards asked for ("responses"), as the
    games begun before them: a card dealt at random does nothing by itself."""
    gv = _gv(db, gid)
    gv[S.AUTO_KEY] = [x for x in gv.get(S.AUTO_KEY) or [] if x not in (what or ("events", "responses"))]
    _store(db, gid, gv)


def _action_game(new_game, admin_api, player_api):
    gid = new_game("ie")["id"]
    _finish_diplomacy(admin_api, player_api, gid)
    for f in POWERS:                                     # the Home Cards (11.2), the moderator for each
        m = admin_api("GET", f"/games/{gid}/ie/impulse/menu", params={"faction": f}).json()
        o = next((o for o in m["options"] if o["kind"] == "home_card"), None)
        if o:
            _act(admin_api, gid, f, "home_card", **o["args"])
    return gid


def _hand(api, gid, f):
    return [c for c in api("GET", f"/games/{gid}/hand", params={"faction": f}).json()
            if c["state"] == "in_hand" and not c["card"]["is_home_card"]]


def _gv(db, gid):
    db.expire_all()
    return copy.deepcopy(db.get(cm.CastleGame, gid).game_variables or {})


def _store(db, gid, gv):
    g = db.get(cm.CastleGame, gid)
    g.game_variables = gv
    flag_modified(g, "game_variables")
    db.commit()


def _warnings(db, gid):
    db.expire_all()
    return [(r.action_data or {}).get("warning", "") for r in
            db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type="ie_seq_warning").order_by(cm.CastleActionLog.id).all()]


def test_a_new_game_stores_enforce_and_the_panel_shows_the_readings(new_game, admin_api, db):
    gid = new_game("ie")["id"]
    s = _seq(admin_api, gid)
    assert all(s["rules"][g] == "enforce" for g in S.ENFORCED)
    assert s["rules"].get("vp", "warn") == "warn" and s["rules"].get("gw", "warn") == "warn"
    assert s["readings"] == {g: list(v) for g, v in S.READINGS.items()}
    assert _gv(db, gid)["ie_rules"] == S.NEW_RULES


def test_a_players_unequivocal_breach_is_refused_and_says_the_way_round(new_game, admin_api, player_api, db):
    gid = _action_game(new_game, admin_api, player_api)
    assert _seq(admin_api, gid)["seq"]["impulse"]["active"] == "germany"
    uk = player_api(SEAT["uk"])
    c = _hand(uk, gid, "uk")[0]
    # the menu and the POST say the same (P1), and the refusal says what to do instead (P9)
    m = uk("GET", f"/games/{gid}/ie/impulse/menu", params={"faction": "uk"}).json()
    o = next(o for o in m["options"] if o["kind"] == "play" and o["args"].get("instance_id") == c["id"])
    assert not o["ok"] and "Germany's impulse" in o["why"] and o["why"].endswith(S.ENFORCED_TAIL)
    r = uk("POST", f"/games/{gid}/cards/{c['id']}/play", params={"faction": "uk"}, json={"play_type": "ops"}, ok=False)
    assert r.status_code == 400 and r.json()["detail"] == o["why"]
    r = _act(uk, gid, "uk", "play", ok=False, **o["args"])
    assert r.status_code == 400 and r.json()["detail"] == o["why"]
    # the moderator, acting for the UK, is never refused (P9): noted in the journal
    admin_api("POST", f"/games/{gid}/cards/{c['id']}/play", params={"faction": "uk"}, json={"play_type": "ops"})
    assert any("not yours" in w for w in _warnings(db, gid))


def test_a_reading_is_accepted_with_its_warning_in_enforce(new_game, admin_api, player_api, db):
    # 5.7 (free_edit.py), question 88: a player's hand edit of an influence marker is a reading
    gid = _action_game(new_game, admin_api, player_api)
    assert _seq(admin_api, gid)["rules"]["influence"] == "enforce" and "map" in _gv(db, gid)["ie_auto"]
    gv = _gv(db, gid)                    # a game from before "board" (tests/test_ie_closed.py: with it, a 403)
    gv["ie_auto"] = [a for a in gv["ie_auto"] if a != "board"]
    _store(db, gid, gv)
    ge = player_api(SEAT["germany"])
    base = _gv(db, gid)["ie_markers"]
    mine = base + [{"kind": "piece", "type": "uk_infl", "space": "morocco"}]
    ge("PATCH", f"/games/{gid}/variables", params={"faction": "germany"},
       json={"game_variables": {"ie_markers": mine}, "base": {"ie_markers": base}})
    assert {"kind": "piece", "type": "uk_infl", "space": "morocco"} in _gv(db, gid)["ie_markers"]
    assert any("not by hand" in w and "Morocco" in w for w in _warnings(db, gid))
    # off: nothing at all
    admin_api("POST", f"/games/{gid}/ie/seq/switch", json={"rules": {"influence": "off"}})
    n = len(_warnings(db, gid))
    base = _gv(db, gid)["ie_markers"]
    ge("PATCH", f"/games/{gid}/variables", params={"faction": "germany"},
       json={"game_variables": {"ie_markers": base + [{"kind": "piece", "type": "uk_infl", "space": "persia"}]},
             "base": {"ie_markers": base}})
    assert len(_warnings(db, gid)) == n


def test_games_under_way_keep_the_rules_they_stored(new_game, admin_api, player_api, db):
    gid = _action_game(new_game, admin_api, player_api)
    uk = player_api(SEAT["uk"])
    for older in ("stored", "none"):
        gv = _gv(db, gid)
        if older == "stored":
            gv["ie_rules"] = dict(OLD_STORED)            # a game created before 23 Dec 2026
        else:
            gv.pop("ie_rules", None)                     # a game with the sequence and no ie_rules
        _store(db, gid, gv)
        assert all(_seq(admin_api, gid)["rules"].get(g, "warn") == "warn" for g in S.GROUPS)
        # the UK plays in Germany's impulse: noted, not refused, as before
        c = _hand(uk, gid, "uk")[0]
        n = len(_warnings(db, gid))
        uk("POST", f"/games/{gid}/cards/{c['id']}/play", params={"faction": "uk"}, json={"play_type": "ops"})
        assert len(_warnings(db, gid)) > n
        # nothing the game does writes its rules over
        _act(admin_api, gid, "uk", "end_impulse", ok=False)
        assert _gv(db, gid).get("ie_rules") == (dict(OLD_STORED) if older == "stored" else None)


def test_switching_the_sequence_on_now_starts_in_enforce_and_keeps_what_was_stored(new_game, admin_api, db):
    gid = new_game("ie")["id"]
    for stored, expect in ((None, S.NEW_RULES), ({"order": "warn", "move": "off"},
                                                  dict(S.NEW_RULES, order="warn", move="off"))):
        admin_api("POST", f"/games/{gid}/ie/seq/switch", json={"on": False})
        gv = _gv(db, gid)
        gv.pop("ie_rules", None)
        if stored:
            gv["ie_rules"] = dict(stored)
        _store(db, gid, gv)
        admin_api("POST", f"/games/{gid}/ie/seq/switch", json={"on": True})
        assert _gv(db, gid)["ie_rules"] == expect

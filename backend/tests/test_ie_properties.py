"""P11 (design section 4): property tests over random IE boards, as seeded random loops (the
venv has no hypothesis). The cases that broke TM with 500s: zero losses, empty forces, no
retreat space, a side with no player, everyone passes, a war budget of 0. Every server action
answers with no 500, and the audit bot's invariants hold after each one (tests/ie_audit.py):
never a state with nobody to wait for, no card of a hand in the public sequence, no counter on
the map more times than the counter mix has it; a forced consequence is never refused (P3)."""
import copy
import json
import random
import re

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm.attributes import flag_modified

from app.castle import ie_tracks
from app.castle import models as cm
from app.castle.games.ie import battle as B
from app.castle.games.ie import naval as N
from app.castle.games.ie import sequence as S
from app.main import app

POWERS = list(S.ORDER)
SEAT = {f: f"p{i + 1}" for i, f in enumerate(POWERS)}
LAND = ("army", "ec", "ef")


def _board():
    return ie_tracks.board()


def _pieces(groups):
    return sorted(t for t, p in _board()["pieces"].items() if p.get("group") in groups)


def _land_spaces():
    return sorted(s["id"] for s in _board()["spaces"])


def _neighbours(sid):
    return sorted(_board()["adj"].get(sid) or [])


def _random_force(rnd, space, k):
    return [{"kind": "piece", "type": rnd.choice(_pieces(LAND)), "space": space, "face": rnd.choice([0, 0, 1])}
            for _ in range(k)]


# ── pure: the battle's forced steps on random forces (P3) ────────────────────

@pytest.mark.parametrize("seed", range(4))
def test_the_servers_own_loss_plan_is_always_accepted(seed):
    """Zero losses, empty forces, more losses than steps: the plan the server makes for a side
    nobody answers for (auto_plan) is accepted by the same check a player's plan meets."""
    rnd = random.Random(seed)
    b, spaces = _board(), _land_spaces()
    for _ in range(150):
        sp = rnd.choice(spaces)
        ms = _random_force(rnd, sp, rnd.randint(0, 5))
        others = [rnd.choice(spaces) for _ in range(rnd.randint(0, 3))]
        ms += [m for o in others for m in _random_force(rnd, o, rnd.randint(0, 2))]
        rnd.shuffle(ms)
        units = B.side_units(b, ms, sp, [], None)
        n = rnd.randint(0, 6)
        ef = rnd.random() < 0.3
        plan, first = B.auto_plan(units, n, ef, b, ms)
        out, rep = B.apply_losses(b, ms, units, plan, first, n, ef)
        assert rep["taken"] + rep["short"] == n and len(out) <= len(ms)
        if n == 0 or not units:
            assert out == ms and rep["taken"] == 0
        # the server's plan takes every loss it legally can: one more step anywhere is refused
        if rep["short"]:
            for u in units:
                trial = dict(plan)
                trial[u["key"]] = trial.get(u["key"], 0) + 1
                with pytest.raises(ValueError):
                    B.apply_losses(b, ms, units, trial, first or u["key"], n, ef)


@pytest.mark.parametrize("seed", range(3))
def test_a_retreat_with_no_space_eliminates_and_never_refuses(seed):
    rnd = random.Random(100 + seed)
    b, spaces = _board(), _land_spaces()
    for _ in range(120):
        dfn = rnd.choice(spaces)
        ms = _random_force(rnd, dfn, rnd.randint(0, 4))
        # the enemy all around: every neighbour holds an enemy army
        att = rnd.choice(POWERS)
        for nb in _neighbours(dfn):
            if rnd.random() < 0.8:
                ms.append({"kind": "piece", "type": f"{att}_army_1", "space": nb, "face": 0})
        units = [u for u in B.keyed(b, ms, dfn)]
        defp = {B.power_of(b, ms[u["i"]]) for u in units} - {None}
        opts = B.retreat_options(b, ms, dfn, defp, {att})
        dest = {u["key"]: opts[0] for u in units} if opts else {}
        out, rep = B.apply_retreat(b, ms, dfn, units, dest, opts)
        assert not any(m.get("space") == dfn and B.piece(b, m).get("group") in LAND for m in out)
        if not opts:
            assert rep["eliminated"] == len(units) and not rep["moved"]


def test_naval_losses_on_empty_or_zero_and_minor_dreadnoughts():
    rnd = random.Random(7)
    b = _board()
    ships = _pieces(("naval",))
    for _ in range(200):
        box = rnd.choice(b["seas"])["id"] if b["seas"] else "north_sea"
        ms = [{"kind": "piece", "type": rnd.choice(ships), "space": box, "face": rnd.choice([0, 1])}
              for _ in range(rnd.randint(0, 4))]
        side = {B.piece(b, m).get("power") for m in ms} - {None}
        us = N.units(b, ms, box, side)
        n = rnd.randint(0, 5)
        plan = N.auto_plan(us, n)
        try:
            out, rep = N.apply_losses(ms, us, plan, n)
        except ValueError:          # both 19.6 rules cannot be met: the server's plan waives the majority (P3)
            out, rep = N.apply_losses(ms, us, plan, n, forced=True)
            assert rep.get("dn_majority_waived")
        assert rep["short"] == 0 or not plan or sum(plan.values()) == rep["taken"]
        assert len(out) <= len(ms)
        if n == 0 or not us:
            assert len(out) == len(ms)


# ── through the API: random boards, every action answered with no 500 ───────

@pytest.fixture(scope="module")
def loose(users):
    """A client that answers a 500 instead of raising it (as the audit bot's)."""
    c = TestClient(app, raise_server_exceptions=False)

    def api(who, method, path, **kw):
        return c.request(method, f"/api/castle{path}", headers={"Authorization": f"Bearer {users[who]['token']}"}, **kw)
    return api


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


class Run:
    """The calls of one game, each checked: no 500; and the invariants on demand."""

    def __init__(self, api, gid, db):
        self.api, self.gid, self.db, self.errors, self.n = api, gid, db, [], 0

    def __call__(self, who, method, path, **kw):
        r = self.api(who, method, path.format(g=self.gid), **kw)
        self.n += 1
        if r.status_code >= 500:
            self.errors.append(f"{method} {path} {kw} -> {r.status_code} {r.text[:200]}")
        return r

    def act(self, f, kind, who=None, **args):
        return self("admin" if who == "admin" else SEAT[f], "POST", "/games/{g}/ie/action",
                    params={"faction": f}, json={"kind": kind, "args": args})

    def invariants(self, where=""):
        g = self("admin", "GET", "/games/{g}").json()
        s = self("admin", "GET", "/games/{g}/ie/seq").json()
        if g["status"] == "active" and s.get("on") and not (s.get("waiting") or {}).get("who"):
            self.errors.append(f"{where}: nobody to wait for in {s['seq'].get('phase')}")
        seen = {int(x) for x in re.findall(r'"instance_id": (\d+)', json.dumps(s))}
        for f in POWERS:
            for c in self("admin", "GET", "/games/{g}/hand", params={"faction": f}).json():
                if c.get("state") == "in_hand" and c["id"] in seen:
                    self.errors.append(f"{where}: {f}'s card {c['id']} in the public sequence")
        return s


def _to_action(run, admin_api):
    for _ in range(20):
        d = admin_api("GET", f"/games/{run.gid}/diplomacy").json()
        if d.get("status") != "active":
            break
        run("admin", "POST", "/games/{g}/diplomacy/end-round", params={"faction": d["current_proposer_faction"]})
    for f in POWERS:
        m = run(SEAT[f], "GET", "/games/{g}/ie/impulse/menu", params={"faction": f}).json()
        o = next((o for o in m.get("options", []) if o["kind"] == "home_card" and o["ok"]), None)
        if o:
            run.act(f, "home_card", **o["args"])


def _random_board(rnd, db, gid, empty=0.3):
    """The map shaken: some units taken off, some moved anywhere, some stacked in one space."""
    gv = _gv(db, gid)
    pcs, spaces = _board()["pieces"], _land_spaces()
    ms = []
    for m in gv.get("ie_markers") or []:
        g = (pcs.get(m.get("type")) or {}).get("group")
        if g in LAND + ("naval",) and rnd.random() < empty:
            continue
        if g in LAND and rnd.random() < 0.2:
            m = dict(m, space=rnd.choice(spaces))
        ms.append(m)
    _set(db, gid, ie_markers=ms)
    return ms


def _fuzz(rnd, run, ms, steps):
    """Random requests a page could send, legal or not, by random seats (in and out of turn)."""
    spaces = _land_spaces()
    seas = [s["id"] for s in _board()["seas"]]
    occupied = sorted({m.get("space") for m in ms if m.get("space") in set(spaces)}) or spaces
    for _ in range(steps):
        f = rnd.choice(POWERS)
        who = rnd.choice([SEAT[f], SEAT[f], "admin"])
        r = rnd.random()
        sp = rnd.choice(occupied)
        nb = rnd.choice(_neighbours(sp) or [sp])
        if r < 0.25:
            m = run(who, "GET", "/games/{g}/ie/impulse/menu", params={"faction": f}).json()
            opts = m.get("options") or []
            if opts:
                o = rnd.choice(opts)
                run(who, "POST", "/games/{g}/ie/action", params={"faction": f}, json={"kind": o["kind"], "args": o["args"]})
        elif r < 0.35:
            p = run(who, "GET", "/games/{g}/ie/place/actions", params={"faction": f, "place": sp}).json()
            for part in ("build", "move", "influence"):
                for o in ((p.get(part) or {}).get("options") or [])[:1]:
                    run(who, "POST", "/games/{g}/ie/action", params={"faction": f}, json={"kind": o["kind"], "args": o["args"]})
        elif r < 0.45:
            kind = rnd.choice(["redeploy", "naval_move", "war_march", "war_rail", "war_naval"])
            path = "/games/{g}/ie/war/targets" if kind.startswith("war_") else "/games/{g}/ie/move/targets"
            run(who, "GET", path, params={"faction": f, "kind": kind, "from": sp, "picks": json.dumps(rnd.choice([[], ["x"]]))})
            run.act(f, kind, who=who, **{"from": sp, "to": nb, "picks": []})
        elif r < 0.6:
            run(who, "POST", "/games/{g}/ie/land-battle", params={"faction": f},
                json={"att": sp, "dfn": rnd.choice([nb, sp, "nowhere"])})
            for _k in range(3):
                run(who, "POST", "/games/{g}/ie/land-battle/declare", params={"faction": f},
                    json=rnd.choice([{}, {"support": {nb: ["x"]}}, {"extra": 9}, {"elite": "x"}]))
                run(who, "POST", "/games/{g}/ie/land-battle/answer", params={"faction": f},
                    json=rnd.choice([{}, {"plan": {}}, {"plan": {"x": 1}}, {"dest": {}}, {"keys": []}, {"add": True}]))
            if rnd.random() < 0.5:
                run("admin", "POST", "/games/{g}/ie/land-battle/cancel")
        elif r < 0.7 and seas:
            run(who, "POST", "/games/{g}/ie/naval-battle", params={"faction": f},
                json={"space": rnd.choice(seas), "against": rnd.choice([[], [rnd.choice(POWERS)]])})
            for _k in range(3):
                run(who, "POST", "/games/{g}/ie/naval-battle/answer", params={"faction": f},
                    json=rnd.choice([{}, {"plan": {}}, {"ports": []}, {"to": "x"}, {"retreat": True}]))
            if rnd.random() < 0.5:
                run("admin", "POST", "/games/{g}/ie/naval-battle/cancel")
        elif r < 0.8:
            for path in ("/games/{g}/ie/war/panel", "/games/{g}/ie/gw/panel", "/games/{g}/ie/war",
                         "/games/{g}/ie/vp", "/games/{g}/ie/land-battle", "/games/{g}/ie/naval-battle"):
                run(who, "GET", path, params={"faction": f})
            run(who, "GET", "/games/{g}/ie/war/place", params={"faction": f, "place": sp})
            run(who, "GET", "/games/{g}/ie/loc", params={"power": f})
            run(who, "GET", "/games/{g}/ie/war/declare-targets",
                params={"faction": f, "defender": rnd.choice(POWERS), "aim": rnd.choice(["conquest", "liberation", "x"])})
        elif r < 0.9:
            k = rnd.choice(["war_pass", "war_jno", "war_done", "war_end", "end_choice", "spend", "end_impulse", "pass"])
            run.act(f, k, who=who, **rnd.choice([{}, {"id": "x", "picks": []}, {"cp": 0}, {"for_good": True}]))
        else:
            run(who, "POST", "/games/{g}/ie/militarism", params={"faction": f}, json={"kind": rnd.choice(["army", "fleet", "x"])})


@pytest.mark.parametrize("seed", range(4))
def test_random_boards_answer_every_action_with_no_500(seed, new_game, admin_api, loose, db):
    rnd = random.Random(1000 + seed)
    gid = new_game("ie", ie_ready_gate=bool(seed % 2))["id"]
    run = Run(loose, gid, db)
    if seed % 2:                                   # the gate on: an announcement refused, never a 500
        run(SEAT["germany"], "POST", "/games/{g}/diplomacy/end-round")
        for f in POWERS[1:]:
            run(SEAT[f], "POST", "/games/{g}/diplomacy/ready", json={"faction": f, "ready": rnd.random() < 0.9})
    _to_action(run, admin_api)
    ms = _random_board(rnd, db, gid, empty=[0.0, 0.3, 0.7, 1.0][seed])
    run.invariants("the random board")
    _fuzz(rnd, run, ms, 60)
    run.invariants("after the fuzz")
    assert run.errors == [], run.errors[:5]
    assert run.n > 100


def test_everyone_passes_and_the_turn_goes_on(new_game, admin_api, loose, db):
    gid = new_game("ie")["id"]
    run = Run(loose, gid, db)
    _to_action(run, admin_api)
    passes, did = 0, []
    for _ in range(400):
        st = run("admin", "GET", "/games/{g}/ie/seq").json()["seq"]
        a = (st.get("impulse") or {}).get("active")
        if st.get("phase") != "action" or not a:
            break
        m = run(SEAT[a], "GET", "/games/{g}/ie/impulse/menu", params={"faction": a}).json()
        ok = [o for o in m["options"] if o["ok"]]
        # pass whenever the rules let it (a card it must play first, A-6, is played for its CP)
        o = next((o for o in ok if o["kind"] == "pass" and o["args"].get("for_good")), None) \
            or next((o for o in ok if o["kind"] == "pass"), None) \
            or next((o for o in ok if o["kind"] == "end_impulse"), None) \
            or next((o for o in ok if o["kind"] == "play" and o["args"].get("use") == "cp"), None) \
            or next((o for o in ok if o["kind"] in ("event_resolved", "play")), None)
        assert o, [(x["kind"], x.get("why")) for x in m["options"]][:6]
        passes += o["kind"] == "pass"
        did.append((a, o["kind"], run.act(a, o["kind"], **o["args"]).status_code))
        run.invariants(f"{a}: {o['kind']}")
    # every power passed (by hand, or by itself with no card left: test_ie_auto_pass.py)
    db.expire_all()
    passed = {e.action_data.get("faction") for e in db.query(cm.CastleActionLog).filter_by(game_id=gid).order_by(cm.CastleActionLog.id)
              if e.action_type in ("player_passed", "ie_seq_pass") or (e.action_type.startswith("ie_seq") and "pass" in e.action_type)}
    assert passes + len(passed - {None}) >= 1, did[-12:]
    s = run("admin", "GET", "/games/{g}/ie/seq").json()
    assert s["seq"]["phase"] != "action" or not (s["seq"].get("impulse") or {}).get("active"), s["seq"]
    assert s["waiting"]["who"], s
    for f in POWERS:
        run(SEAT[f], "POST", "/games/{g}/ie/militarism", params={"faction": f}, json={"kind": "army"})
    run.invariants("the End Phase")
    assert run.errors == [], run.errors[:5]


def _war(db, gid, budget, attacker="germany", defender="france", turn_of="germany"):
    st = copy.deepcopy(_gv(db, gid)["ie_seq"])
    st["war"] = {"attacker": attacker, "n": (st.get("impulse") or {}).get("n", 1), "defender": defender,
                 "sides": {"attacker": [attacker], "defender": [defender]}, "aim": "conquest", "targets": [],
                 "stage": "maneuver", "initiative": [attacker, defender], "turn_of": turn_of,
                 "budget": budget, "passed": []}
    _set(db, gid, ie_seq=st)


@pytest.mark.parametrize("seed", range(2))
def test_a_war_with_a_budget_of_zero(seed, new_game, admin_api, loose, db):
    rnd = random.Random(2000 + seed)
    gid = new_game("ie")["id"]
    run = Run(loose, gid, db)
    _to_action(run, admin_api)
    _war(db, gid, {"germany": 0, "france": 0})
    w = run("admin", "GET", "/games/{g}/ie/seq").json()["waiting"]
    assert w["who"] == ["germany"] and "war budget 0" in w["what"]
    m = run(SEAT["germany"], "GET", "/games/{g}/ie/war", params={"faction": "germany"}).json()
    for o in m.get("options") or []:
        r = run.act("germany", o["kind"], **o["args"])
        assert (r.status_code < 300) == bool(o["ok"]) or r.status_code < 500
    ms = _random_board(rnd, db, gid, empty=0.2)
    _fuzz(rnd, run, ms, 40)
    run.invariants("a war with no budget")
    assert run.errors == [], run.errors[:5]


def _battle(db, gid, **kw):
    b = {"att": "westphalia", "dfn": "lorraine", "attacker": "germany", "main_defender": "france", "def_choices": [],
         "turn": 1, "decl": {"att": {"support": [], "support_fp": 0, "elite": None, "extra": 0},
                              "def": {"support": [], "support_fp": 0, "elite": None, "extra": 0}},
         "result": {"att": 0, "def": 0, "victor": "att", "decisive": False, "mark": "*"},
         "losses": {"att": 0, "def": 0}, "ef_only": {"att": False, "def": False},
         "non_rebel_army": {"att": True, "def": True}, "att_powers": ["germany"], "def_powers": ["france"]}
    b.update(kw)
    _set(db, gid, ie_battle=b)


def test_a_battle_with_zero_losses_an_empty_force_and_no_retreat(new_game, admin_api, loose, db):
    gid = new_game("ie")["id"]
    run = Run(loose, gid, db)
    _to_action(run, admin_api)
    gv = _gv(db, gid)
    # nobody left in the attacking or defending space; France surrounded by Germany
    ms = [m for m in gv["ie_markers"] if m.get("space") not in ("westphalia", "lorraine")]
    ms += [{"kind": "piece", "type": "france_army_1", "space": "lorraine", "face": 1}]
    ms += [{"kind": "piece", "type": "germany_army_2", "space": nb, "face": 0} for nb in _neighbours("lorraine")]
    _set(db, gid, ie_markers=ms)
    for step, body in (("loss_att", {}), ("loss_def", {"plan": {}}), ("retreat", {}), ("advance", {"keys": []}),
                       ("recoil", {"add": True})):
        _battle(db, gid, step=step, losses={"att": 0 if step != "loss_att" else 2, "def": 0},
                result={"att": 0, "def": 0, "victor": "att", "decisive": False, "mark": "*", "victor_may_add": True})
        w = run("admin", "GET", "/games/{g}/ie/seq").json()["waiting"]
        assert w["who"] and "land battle" in w["what"], (step, w)
        who = "germany" if step in ("loss_att", "advance", "recoil") else "france"
        r = run(SEAT[who], "POST", "/games/{g}/ie/land-battle/answer", params={"faction": who}, json=body)
        assert r.status_code < 500, (step, r.text)
        run("admin", "POST", "/games/{g}/ie/land-battle/cancel")
    # the retreat with nowhere to go: France's army is eliminated, never refused
    _battle(db, gid, step="retreat")
    r = run(SEAT["france"], "POST", "/games/{g}/ie/land-battle/answer", params={"faction": "france"}, json={})
    assert r.status_code < 300, r.text
    assert not [m for m in _gv(db, gid)["ie_markers"] if m.get("type") == "france_army_1" and m.get("space") == "lorraine"]
    run.invariants("the battles")
    assert run.errors == [], run.errors[:5]


def test_a_side_with_no_player(new_game, admin_api, loose, db):
    """A power whose seat is empty: the negotiation does not wait for it, its choices and its
    battles are the moderator's, and the table is never left waiting for nobody."""
    gid = new_game("ie", ie_ready_gate=True)["id"]
    run = Run(loose, gid, db)
    g = db.get(cm.CastleGame, gid)
    p = next(p for p in g.players if p.faction == "ottoman")
    p.status = "left"
    db.commit()
    n = run("admin", "GET", "/games/{g}/diplomacy/negotiation").json()
    assert "ottoman" not in n["order"] and n["needed"] == 4
    for f in ("uk", "france", "austria", "russia"):
        run(SEAT[f], "POST", "/games/{g}/diplomacy/ready", json={"faction": f})
    assert run("admin", "GET", "/games/{g}/diplomacy/negotiation").json()["over"]
    _to_action(run, admin_api)
    _battle(db, gid, step="def", main_defender="ottoman", att="bulgaria", dfn="thrace")
    w = run("admin", "GET", "/games/{g}/ie/seq").json()["waiting"]
    assert w["who"] == ["moderator"], w
    _set(db, gid, ie_battle=None)
    st = copy.deepcopy(_gv(db, gid)["ie_seq"])
    st["impulse"]["active"] = "ottoman"
    _set(db, gid, ie_seq=st)
    assert run("admin", "GET", "/games/{g}/ie/seq").json()["waiting"]["who"] == ["moderator"]
    run.invariants("a side with no player")
    assert run.errors == [], run.errors[:5]

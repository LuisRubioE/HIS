"""TM: the fourth audit of December 2026, the sea: the naval battle of a war that breaks out (9.4), the Naos,
the piracy, the ports."""
import copy

import pytest

from app.castle import deck_engine as de, models as cm
from app.castle.games.tm import diplomacy as DIP
from app.castle.games.tm import engagement as E
from app.castle.games.tm import naval as N
from app.castle.games.tm import open_questions as OQ
from tests.test_rules_tm_engagement import Fake
from tests.test_tm_audit2_f import card, dice
from tests.test_tm_audit3_a import R, tab  # noqa: F401  (the fixture)
from tests.test_tm_audit_move import _gv, _ship, _u

FOUR = ("muslim", "portugal", "spain", "france")


def _sea(*ships, war=(), **extra):
    gv = _gv(war=war, **extra)
    gv["tm_markers"] = [m for m in gv["tm_markers"] if not str(m.get("ctype", "")).endswith(".ns")]
    gv["tm_markers"] += [copy.deepcopy(m) for z, p in ships for m in _ship(z, p)]
    gv.pop(N.SEA_WARS, None)
    return gv


# ── CORD-4: only the ships of the two powers now at war (9.4) ────────────────

def _peace(gv, *pairs):
    for a, b in pairs:
        DIP._set_relation(gv, a, b, None)
    return gv


def test_cord4_the_papal_squadron_of_an_ally_is_not_in_its_wars():
    gv = _peace(_sea(("tyrrhenian", "papacy"), ("tyrrhenian", "spain"), papacy_ally="france"), ("spain", "france"))
    DIP._set_relation(gv, "spain", "france", "war")
    assert N.SEA_WARS not in gv and not N.outbreak_waits(gv, 4) and OQ.held(gv, 4) is None


def test_cord4_nor_the_beltranejos_in_those_of_portugal():
    gv = _peace(_sea(("cadiz", "beltranejos"), ("cadiz", "north_africa")), ("portugal", "north_africa"))
    DIP._set_relation(gv, "portugal", "north_africa", "war")
    assert N.SEA_WARS not in gv


def test_cord4_a_war_on_the_papacy_is_not_its_allys():
    gv = _peace(_sea(("lion", "spain"), ("lion", "france"), papacy_ally="spain"), ("spain", "france"), ("france", "papacy"))
    DIP._set_relation(gv, "france", "papacy", "war")
    assert N.SEA_WARS not in gv
    gv["tm_markers"] += _ship("tyrrhenian", "papacy") + _ship("tyrrhenian", "france")
    _peace(gv, ("france", "papacy"))
    DIP._set_relation(gv, "france", "papacy", "war")
    assert N._shared(gv, 4, "france", "papacy") == ["tyrrhenian"]


@pytest.mark.parametrize("papal, real", (("lion", "tyrrhenian"), ("tyrrhenian", "lion")))
def test_cord4_the_true_battle_is_fought_wherever_the_papal_ships_are(papal, real):
    gv = _peace(_sea((papal, "papacy"), (papal, "spain"), (real, "france"), (real, "spain"), papacy_ally="france"), ("spain", "france"))
    DIP._set_relation(gv, "spain", "france", "war")
    port = Fake(dict(gv, tm_window_cfg={}), dice=[6, 6, 1, 1] + [3] * 40)
    assert N.outbreaks(port)
    assert [x["place"] for x in port.logged("tm_naval_outbreak")] == [N.mv.place_name(real)]


def test_cord4_a_papal_squadron_beside_the_french_does_not_fight():
    gv = _peace(_sea(("lion", "papacy"), ("lion", "spain"), ("lion", "france"), papacy_ally="france"), ("spain", "france"))
    DIP._set_relation(gv, "spain", "france", "war")
    port = Fake(gv, dice=[3] * 40)
    st = N.outbreak_due(port)
    assert st["fight"]["def_powers"] == ["france"] and st["fight"]["att_powers"] == ["spain"]


def test_cord4_a_game_saved_with_the_phantom_battle_goes_on(tab, monkeypatch):
    dice(monkeypatch)
    gv = _peace(_sea(("tyrrhenian", "papacy"), ("tyrrhenian", "spain"), papacy_ally="france"), ("spain", "france"))
    DIP._set_relation(gv, "spain", "france", "war")
    t = tab(gv, who=None)
    for p in t.game.players:
        p.passed_current_turn = True
    t.db.commit()
    t.put(tm_winter_started_turn=4, forced_events_applied_turn=4,
          tm_resources={"turn": 4, "done": {}, "pending": {}, "started": True, "await_events": True}, **{N.SEA_WARS: [["spain", "france"]]})
    r = t.post("spain", "/tm/resources/roll", key="home:spain", opts={"plan": {}})
    assert "naval battle" not in r.text, r.text
    assert not t.log("tm_naval_outbreak")


def test_cord4_a_battle_left_unopened_behind_the_phantom_opens_when_asked(tab, monkeypatch):
    """The Winter's roll itself opens it: nobody waits for a battle he cannot see."""
    dice(monkeypatch)
    gv = _peace(_sea(("lion", "papacy"), ("lion", "spain"), ("tyrrhenian", "france"), ("tyrrhenian", "spain"), papacy_ally="france"),
                ("spain", "france"))
    DIP._set_relation(gv, "spain", "france", "war")
    t = tab(gv, who=None)
    t.put(tm_winter_started_turn=4, forced_events_applied_turn=4,
          tm_resources={"turn": 4, "done": {}, "pending": {}, "started": True, "await_events": True}, **{N.SEA_WARS: [["spain", "france"]]})
    r = t.post("spain", "/tm/resources/roll", key="home:spain", opts={"plan": {}})
    assert t.st and t.st["to"] == "tyrrhenian" and r.status_code == 400 and "still being resolved" in r.text, r.text
    t.answer_all()
    assert not t.gv.get(N.SEA_WARS) and len(t.log("tm_naval_outbreak")) == 1


# ── CORA-2: the other phases wait for that battle ────────────────────────────

def _cp(t, who, n=9):
    return [card(t, f"TM-9{who[0]}", "A card", who, ops_value=n)]


def _war_segment(tab, *more):
    ships = [("alboran", "north_africa")] * 2 + [("alboran", "france")] * 2 + list(more)
    t = tab(_peace(_sea(*ships), ("north_africa", "france")), turn=2, who=None)
    t.db.query(cm.CastleHeadlinesPhase).filter_by(game_id=t.gid).delete()
    t.db.add(cm.CastleDiplomacyPhase(game_id=t.gid, turn_number=2, status="completed"))
    t.db.commit()
    t.call("muslim", "GET", "/tm/diplomacy")
    return t


def _declare(t):
    r = t.post("muslim", "/tm/diplomacy/declare", decls=[{"by": "north_africa", "target": "france"}], pay_ids=_cp(t, "muslim"))
    assert r.status_code == 200, r.text


def test_cora2_the_next_declaration_waits_for_the_battle(tab, monkeypatch):
    dice(monkeypatch)
    t = _war_segment(tab)
    _declare(t)
    assert t.st["outbreak"] and t.st["to"] == "alboran"
    r = t.post("portugal", "/tm/diplomacy/declare", decls=[])
    assert r.status_code == 409 and "outbreak of war" in r.text and t.gv["tm_dipl"]["war"]["idx"] == 1, r.text
    # decided ahead, it waits too, and goes on by itself after the battle
    assert t.post("portugal", "/tm/plan", what="war", none=True).status_code == 200
    assert t.gv["tm_dipl"]["war"]["idx"] == 1 and t.st
    t.answer_all()
    assert t.gv["tm_dipl"]["war"]["idx"] == 2
    assert t.post("spain", "/tm/diplomacy/declare", decls=[]).status_code == 200


def test_cora2_espionage_and_the_headlines_wait_too(tab, monkeypatch):
    dice(monkeypatch)
    t = _war_segment(tab)
    esp = card(t, "TM-074", "Espionage", "muslim", ops_value=2)
    _declare(t)
    assert t.call("moderator", "POST", "/tm/diplomacy/skip").status_code == 200           # the moderator may go on
    assert t.call("muslim", "GET", "/tm/headlines").status_code == 200 and t.st
    assert t.post("muslim", "/tm/espionage/play", target="france").status_code == 409
    a, b = card(t, "TM-91", "H", "france"), card(t, "TM-92", "S", "france")
    sub = lambda: t.post("france", "/tm/headlines/submit", headline_card_instance_id=a, support_card_instance_id=b)
    assert sub().status_code == 409
    t.answer_all()
    assert t.post("muslim", "/tm/espionage/play", target="france").status_code == 200 and esp
    t.db.expire_all()


def test_cora2_the_spring_deployments_wait(tab, monkeypatch):
    dice(monkeypatch)
    t = _war_segment(tab)
    t.db.add(cm.CastleHeadlinesPhase(game_id=t.gid, turn_number=2, status="completed", current_rank=0, extra_state={}))
    t.db.commit()
    gv = copy.deepcopy(t.gv)
    DIP._set_relation(gv, "north_africa", "france", "war")
    t.put(**gv, tm_spring={"turn": 2, "stage": "troops", "idx": 3, "order": list(FOUR), "done": {}})
    skip = [{"power": p, "skip": True} for p in ("france", "catalonia")]
    # left unopened by a game saved before: the first who asks opens it
    r = t.post("france", "/tm/spring/deploy", plans=skip)
    assert r.status_code == 409 and t.st["outbreak"], r.text
    t.answer_all()
    r = t.post("france", "/tm/spring/deploy", plans=skip)
    assert r.status_code == 200, r.text


def test_cora2_the_headline_that_began_the_war_holds_the_next_until_its_battle_is_over(tab, monkeypatch):
    dice(monkeypatch)
    t = tab(_peace(_sea(("lion", "spain"), ("lion", "france")), ("spain", "france")), turn=2, who=None)
    t.db.query(cm.CastleHeadlinesPhase).filter_by(game_id=t.gid).delete()
    seat = {p.faction: p.id for p in t.game.players}
    ph = cm.CastleHeadlinesPhase(game_id=t.gid, turn_number=2, status="revealed", current_rank=3, extra_state={})
    t.db.add(ph)
    t.db.flush()
    pid = ph.id
    for rank, f in ((3, "spain"), (4, "portugal")):
        h = card(t, "TM-068", "Armagnac Rebels", f) if rank == 3 else card(t, "TM-91", "H", f)
        s = card(t, "TM-92", "S", f)
        for i in (h, s):
            t.db.get(cm.CastleGameCardInstance, i).state = "headlines_committed"
        t.db.add(cm.CastleHeadlinesSubmission(phase_id=pid, player_id=seat[f], rank=rank, headline_card_instance_id=h,
                                              support_card_instance_id=s))
    t.db.commit()
    phase = lambda: (t.db.expire_all(), t.db.get(cm.CastleHeadlinesPhase, pid))[1]
    r = t.post("spain", "/tm/headlines/play-current", notes="")
    assert r.status_code == 200, r.text
    for _ in range(4):
        if t.first != OQ.EVENT:
            break
        who = t.gv["tm_event"].get("form", {}).get("who") or OQ.first(t.gv, 2)["who"][0]
        out = {}
        for f in t.gv["tm_event"]["form"]["fields"]:
            vals = [o["value"] for o in f["options"]]
            out[f["key"]] = ["yes"] if "yes" in vals else vals[:max(f["min"], 1)]
        r = t.post(who, "/tm/event", answers=out)
        assert r.status_code == 200, r.text
    assert E.at_war(t.gv, "spain", "france") and t.st and t.st["outbreak"]
    assert phase().current_rank == 3
    assert t.post("portugal", "/tm/headlines/pick-minor-power", skip=True).status_code in (400, 409)
    t.answer_all()
    if (phase().extra_state or {}).get("waiting"):
        assert t.post("spain", "/tm/headlines/end-impulse").status_code == 200
    assert phase().current_rank == 4
    assert t.post("portugal", "/tm/headlines/pick-minor-power", skip=True).status_code == 200

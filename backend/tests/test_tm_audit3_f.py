"""TM: the third audit (27 Dec 2026): what the moderator's undo gives back, when Response and Combat
cards may be played, and the CP of cards and resources. Each test names its finding and its rule."""
import copy
import json

import pytest

from app.castle import deck_engine as de, models as cm
from app.castle.games.tm import assault as AS
from app.castle.games.tm import battle as B
from app.castle.games.tm import engagement as E
from app.castle.games.tm import impulses as IMP
from app.castle.games.tm import sieges as SG
from app.castle.games.tm import ov_war as OV
from app.castle.games.tm import windows as W
from app.castle.games.tm.engagement_db import DbPort
from app.castle.games.tm.events_db import EventPort
from tests.test_tm_audit2_c import table            # noqa: F401 — the fixture: real cards, through HTTP
from tests.test_tm_audit2_f import dice
from tests.test_tm_audit_move import _gv, _lead, _ship, _u

FOUR = ("muslim", "portugal", "spain", "france")


def raw(t, who, method, path, json=None, **params):
    api = t.admin if who == "moderator" else t.api[who]
    if who != "moderator":
        params.setdefault("faction", who)
    return api(method, f"/games/{t.gid}{path}", json=json, params=params, ok=False)


def last(t):
    t.db.expire_all()
    return t.db.query(cm.CastleCommand.seq).filter_by(game_id=t.gid).order_by(cm.CastleCommand.seq.desc()).first()[0]


def settle(t):
    """A recorded command after the test's own writes: the undo goes back to it, what is derived is worked out."""
    r = t.admin("PATCH", f"/games/{t.gid}/variables", json={"game_variables": {"tm_note": "set up"}}, params={"faction": "moderator"})
    assert r.status_code == 200
    return last(t) + 1


def recruit(t, who="spain", action="regular", code=200):
    menu = {a["key"]: a for a in t.call(who, "GET", "/tm/actions")["actions"]}
    return t.act(who, action, menu[action]["choices"][0]["value"], code)


def undo(t, to):
    r = raw(t, "moderator", "POST", "/moderator/undo", {"to_seq": to})
    assert r.status_code == 200, r.text


def board(t, *groups, cfg="held", per=None, **kw):
    """The map as made here (tests.test_tm_audit_move._gv), and every window asked of who holds its card."""
    gv = {k: v for k, v in _gv(*groups, **kw).items() if k not in ("tm_window_cfg", "tm_rules", "tm_impulse")}
    t.set(**gv, tm_window_cfg={p: dict({g: cfg for g in W.GROUPS}, **((per or {}).get(p) or {})) for p in FOUR})


# ── UNDO: what was undone was neither played nor rolled ──────────────────────

def test_undo1_a_mandatory_event_given_back_is_played_again(table):
    t = table()
    t.ready("muslim", 2, {"muslim": ["TM-022"], "spain": ["TM-093"]})
    k = settle(t)
    t.play("muslim", "TM-022")
    undo(t, k)
    assert t.state_of("TM-022") == "in_hand"
    t.play("muslim", "TM-022")
    assert t.state_of("TM-022") != "in_hand"


def test_undo1_a_redo_counts_it_again(table):
    t = table()
    t.ready("spain", 2, {"spain": ["TM-093", "TM-081"]})
    k = settle(t)
    t.play("spain", "TM-093")
    assert de._tm_event_played_this_turn(t.db, t.game(), "TM-093")
    undo(t, k)
    assert not de._tm_event_played_this_turn(t.db, t.game(), "TM-093")
    undo(t, last(t))                                      # the undo undone: it was played after all
    assert de._tm_event_played_this_turn(t.db, t.game(), "TM-093")


def test_undo2_a_wedding_undone_is_rolled_again(table):
    t = table()
    t.ready("spain", 4)
    t.set(tm_weddings={"dowry": {"isabella": 3}})
    seq = de._log(t.db, t.gid, 4, None, "t", "tm_wedding", {"action": "wedding", "bride": "isabella"}).sequence_number
    de._log(t.db, t.gid, 4, None, "t", "moderator_undo", {"log_from": seq, "log_to": seq})
    t.db.commit()
    de._tm_marriage_phase(t.db, t.game(), 4, None, "CASTLE")
    t.db.commit()
    assert [d for d in t.logs("tm_wedding") if d.get("auto") and d.get("bride") == "isabella" and d.get("action") == "wedding"]


def test_undo3_a_card_taken_back_was_not_played(table):
    t = table()
    t.ready("spain", 2, {"spain": ["TM-108", "TM-093"]})
    t.play("spain", "TM-108", "ops")
    assert ("spain", "TM-108", False) in de.tm_played_this_turn(t.db, t.game())
    t.call("spain", "POST", "/tm/actions/undo")
    assert de.tm_played_this_turn(t.db, t.game()) == []
    from app.castle.games.tm.events_db import EventPort
    t.card("TM-108", None, "discarded")
    pile = {x["nid"]: x for x in EventPort(t.db, t.game(), None, "t").discard_pile("spain")}
    assert pile["TM-108"]["mine_this_turn"] is False
    t.card("TM-108", "spain")
    t.play("spain", "TM-108", "ops")                      # played after all
    assert ("spain", "TM-108", False) in de.tm_played_this_turn(t.db, t.game())


def test_undo4_the_last_turn_reverted_names_a_winner(table):
    t = table()
    t.ready("spain", 7)
    t.game().max_turns = 7
    t.db.commit()
    first = de._tm_victory_phase(t.db, t.game(), 7, None, "t")
    assert first and first["winners"]
    de.tm_revert_victory(t.db, t.game(), None, "t")
    again = de._tm_victory_phase(t.db, t.game(), 7, None, "t")
    assert again and again["winners"]
    # before the last turn, the victory reverted is not declared again for that turn
    de.tm_revert_victory(t.db, t.game(), None, "t")
    t.game().max_turns = 8
    t.db.commit()
    assert de._tm_victory_phase(t.db, t.game(), 7, None, "t") is None


def test_undo6_the_offer_and_the_route_agree(table):
    t = table()
    t.ready("spain", 2, {"spain": ["TM-093", "TM-081"]})
    t.set(**{k: v for k, v in _gv(_u("toledo", "castile", 1)).items() if k in ("tm_board", "tm_markers")})
    settle(t)
    t.play("spain", "TM-093", "ops")
    assert t.call("spain", "GET", "/tm/actions")["undo"]["card"]
    k = last(t) + 1
    recruit(t)
    undo(t, k)                                            # the state after the play again: offered, and it works
    assert t.call("spain", "GET", "/tm/actions")["undo"]["card"]
    de._log(t.db, t.gid, 2, None, "t", "show_cards", {"from_faction": "spain"})
    t.db.commit()
    assert t.call("spain", "GET", "/tm/actions")["undo"] is None
    t.call("spain", "POST", "/tm/actions/undo", 400)


def test_undo6_after_the_moderators_undo_it_is_taken_back(table):
    t = table()
    t.ready("spain", 2, {"spain": ["TM-093", "TM-081"]})
    t.set(**{k: v for k, v in _gv(_u("toledo", "castile", 1)).items() if k in ("tm_board", "tm_markers")})
    settle(t)
    t.play("spain", "TM-093", "ops")
    k = last(t) + 1
    recruit(t)
    undo(t, k)
    t.call("spain", "POST", "/tm/actions/undo")
    assert t.state_of("TM-093") == "in_hand"


def test_fixcp9_a_pass_that_fails_is_told_to_its_player_alone(table):
    t = table()
    t.ready("spain", 4, {"spain": ["TM-093", "TM-081"], "france": ["TM-032", "TM-083"], "portugal": ["TM-043"], "muslim": ["TM-064"]})
    t.set(tm_pass_plan={"france": "good"})
    t.play("spain", "TM-093", "ops")
    t.end("spain")
    assert t.logs("tm_pass_plan_failed") == []
    mine = t.call("france", "GET", "/tm/waiting")["my_plans"]["pass"]
    assert "Alexander VI" in mine["dropped"]
    assert "my_plans" not in t.call("spain", "GET", "/tm/waiting", faction="france")
    # a line of a game older than this: its player's only
    de._log(t.db, t.gid, 4, None, "france", "tm_pass_plan_failed", {"faction": "france", "why": "Must play before passing: X"})
    t.db.commit()
    seen = lambda who: any(e["action_type"] == "tm_pass_plan_failed" for e in raw(t, who, "GET", "/log").json())
    assert seen("france") and not seen("spain") and not seen("moderator")
    t.play("france", "TM-032")                            # the notice goes with his next play
    assert "pass" not in t.call("france", "GET", "/tm/waiting")["my_plans"]


# ── when Response and Combat cards may be played ─────────────────────────────

NASRID = [("nasrid", "spain")]
REST = {"muslim": ["TM-064"], "portugal": ["TM-043"], "spain": ["TM-093"], "france": ["TM-121"]}      # every hand with a card
SPAINS = [{"cls": "castile|inf|R", "n": 4}, {"item": {"kind": "leader", "id": "ferdinand"}}]
STAY = {"avoid": "decline", "withdraw_ask": "stay", "b_charge_att": "no_charge", "b_charge_def": "no_charge"}


def hands(**more):
    return {f: REST[f] + more.get(f, []) for f in FOUR}


def set_up(t, who, turn, held, *groups, cfg="never", per=None, **kw):
    """The impulse of `who` (nobody asked before it), these hands and this map."""
    t.ready(who, turn, held)
    board(t, *groups, cfg=cfg, per=per, **kw)


def besieged_malaga(t, who, held, cfg="never", per=None):
    set_up(t, who, 4, held, _u("malaga", "castile", 4), _lead("malaga", "ferdinand"), _u("malaga", "nasrid", 2),
           cfg=cfg, per=per, ctrl={"malaga": "nasrid", "granada": "nasrid", "alhama": "castile"}, war=NASRID)
    t.set(tm_sieges=SG.record(t.gv, "malaga", "spain", ["castile"], "muslim", ["nasrid"], 3, 0)["tm_sieges"])


def loja(t, who, held, n=3, cfg="never", per=None, turn=4):
    """Castilians in Alhama, Nasrids in Loja: a field battle at one move."""
    set_up(t, who, turn, held, _u("alhama", "castile", 5), _u("loja", "nasrid", n), _u("ronda", "nasrid", 1),
           cfg=cfg, per=per, ctrl={"alhama": "castile", "loja": "nasrid", "ronda": "nasrid", "granada": "nasrid"}, war=NASRID)


def card(t, f, nid, code=200, **data):
    r = raw(t, f, "POST", "/tm/engagement", {"action": "card", "data": dict(data, nid=nid), "q": W.question(E.state(t.gv))})
    assert r.status_code == code, r.text[:300]
    return r


def walk(t, *stop, limit=30):
    """Every question of the sequence answered with nothing, up to one of these steps or its end."""
    for _ in range(limit):
        st = E.state(t.gv)
        if not st or st["step"] in stop:
            return st
        who = st["waiting"][0]
        action, data = "done" if st["step"].endswith(("_catt", "_cdef")) else STAY.get(st["step"], "pass"), {}
        if (st.get("pending") or {}).get("ask") == "losses":
            lo = (st.get("loss_queue") or [None])[0]
            picks = B.loss_options(t.gv, lo["space"], lo["powers"], lo["n"], lo["first_cav"], lo.get("half", True),
                                   lo.get("split", False), lo.get("all_cav", False)) if lo else \
                E.loss_choices(t.gv, st["pending"]["space"], st["losses"]["powers"], st["pending"]["n"])
            action, data = "losses", {"picks": picks[0]}
        r = raw(t, who, "POST", "/tm/engagement", {"action": action, "data": data, "q": W.question(st)})
        assert r.status_code == 200, (st["step"], action, r.text[:300])
    raise AssertionError("the sequence does not end")


def assault(t, who, nid=None, code=200):
    r = raw(t, who, "POST", "/tm/assault", {"space": "malaga", "picks": SPAINS, **({"card": nid} if nid else {})})
    assert r.status_code == code, r.text[:300]
    return r


def gate_closed(t):
    if de.tm_gate(t.gv, t.game().current_turn):
        assert raw(t, "moderator", "POST", "/tm/impulse-gate", {"action": "close"}).status_code == 200


def cfg_of(t, who):
    return raw(t, who, "GET", "/tm/window-config").json()


def test_cards1_no_immediate_assault_before_the_action_phase(table):
    t = table()
    besieged_malaga(t, "spain", hands(france=["TM-055"], portugal=["TM-052"]))
    assert "TM-055" in str(cfg_of(t, "france").get("assault_cards"))
    ph = t.phase()
    ph.status = "pending"
    t.db.commit()
    assert not de._tm_in_action_phase(t.db, t.game())
    assert "Action Phase" in assault(t, "france", "TM-055", 400).json()["detail"]
    assert "Action Phase" in assault(t, "portugal", "TM-052", 400).json()["detail"]
    assert "TM-055" not in str(cfg_of(t, "france").get("assault_cards"))
    assert t.state_of("TM-055") == "in_hand" and not E.state(t.gv)


@pytest.mark.parametrize("nid,cp", [("TM-044", 2), ("TM-058", 4)])
def test_cards3_a_response_card_for_its_cp_is_a_card_of_the_impulse(table, nid, cp):
    """TM-080: "Now play any card from your hand as a brand new impulse", for its CP too (6.1)."""
    t = table()
    t.ready("spain", 4, hands(spain=["TM-080", nid]))
    board(t, cfg="never")
    t.play("spain", "TM-080")
    t.play("spain", nid, "ops")
    assert t.impulse()["kind"] == "ops" and t.left("spain") == cp, t.gv["tm_impulse"]


def test_cards4_witchcraft_leaves_two_cp_of_ruler_falls_ill(table):
    """TM-062: "the player ... receives just 2CP of actions"; TM-090's impulse is noted before the pause."""
    t = table()
    t.ready("spain", 4, hands(spain=["TM-090"], france=["TM-062"]))
    board(t, cfg="never")
    assert raw(t, "france", "POST", "/tm/response-config", {"mode": "pause", "targets": {"TM-090": "any"}}).status_code == 200
    r = raw(t, "spain", "POST", "/events/tm-090", {"instance_id": t.inst("TM-090").id, "target_faction": "france"})
    assert r.status_code == 200 and t.gv.get("pending_witchcraft"), r.text
    r = raw(t, "france", "POST", "/events/witchcraft-response", {"use": True, "faction": "france"})
    assert r.status_code == 200, r.text
    assert t.left("spain") == 2 and "cancelled by Witchcraft" in t.impulse()["card"] and t.impulse()["kind"] == "ops"


def test_cards5_a_card_of_any_time_interrupts_ones_own_impulse(table):
    t = table()
    loja(t, "spain", hands(spain=["TM-061", "TM-053"]))
    t.play("spain", "TM-093", "ops")
    gate_closed(t)
    left = t.left("spain")
    assert t.why("spain", "TM-061") is None
    t.play("spain", "TM-061")
    assert t.impulse()["player"] == "spain" and t.left("spain") == left


def test_cards6_and_9_nothing_from_the_hand_in_the_middle_of_a_combat(table, monkeypatch):
    """TM-061: "just before an assault or field battle", in its window, never with the dice on the table; and no
    card for its CP either: the action "is then executed to completion" (11.1)."""
    t = table()
    dice(monkeypatch, 6, 6, 6, 6, 6, 6, then=1)
    besieged_malaga(t, "muslim", hands(france=["TM-055", "TM-052"], muslim=["TM-061", "TM-044"], portugal=["TM-053"]),
                    per={"france": {"after_assault": "held"}})
    assert t.why("muslim", "TM-061") is None and t.why("muslim", "TM-044", "ops") is None
    assault(t, "france", "TM-055")
    assert walk(t, "a_after")["step"] == "a_after"
    for f, nid, kind in (("muslim", "TM-061", "event"), ("portugal", "TM-053", "event"),
                         ("muslim", "TM-044", "ops"), ("muslim", "TM-064", "ops")):
        t.play(f, nid, kind, code=400)
        assert t.state_of(nid) == "in_hand"
    offered = {c["card"]["card_natural_id"]: c.get("tm_play") for c in raw(t, "muslim", "GET", "/hand").json()}
    assert offered["TM-044"]["ops"] and offered["TM-061"]["event"], offered      # the hand says why


def test_cards7_a_player_plays_both_his_cards_in_one_window(table):
    """6.1 sets no limit to the responses of a player."""
    t = table()
    loja(t, "spain", hands(muslim=["TM-053", "TM-061"]), per={"muslim": {"before_battle": "held"}})
    t.play("spain", "TM-093", "ops")
    gate_closed(t)
    t.put("alhama", ("castile.inf.1", 1, "M"), ("castile.inf.1", 1, "M"))
    r = raw(t, "spain", "POST", "/tm/move", {"from": "alhama", "to": "loja", "picks": [{"cls": "castile|inf|R", "n": 2}, {"cls": "castile|inf|M", "n": 2}]})
    assert r.status_code == 200, r.text
    assert walk(t, "b_resp")["step"] == "b_resp"
    card(t, "muslim", "TM-053", remove=[{"space": "loja", "cls": "castile|inf|M", "n": 1}])
    st = E.state(t.gv)
    assert st["step"] == "b_resp" and st["waiting"] == ["muslim"]
    card(t, "muslim", "TM-061", add=[{"space": "loja", "power": "nasrid", "n": 4}])
    assert (E.state(t.gv) or {}).get("step") != "b_resp"


def test_cards10_witchcraft_only_in_the_action_phase(table, monkeypatch):
    """TM-062: "a card played by another player during the Action Phase"."""
    t = table()
    dice(monkeypatch)
    loja(t, "spain", hands(spain=["TM-042"], portugal=["TM-062"]), cfg="held")
    t.play("spain", "TM-093", "ops")
    gate_closed(t)
    t.move("spain", "alhama", "loja", "castile|inf|R", 4)
    walk(t, "b_catt")
    port = DbPort(t.db, t.game(), None, "t")
    assert B.cancel_cards(port) == ["TM-048", "TM-062"]
    monkeypatch.setattr(de, "_tm_in_action_phase", lambda db, game: False)
    assert B.cancel_cards(port) == ["TM-048"]
    card(t, "spain", "TM-042")
    assert E.state(t.gv)["step"] != "b_cancel" and t.state_of("TM-062") == "in_hand"


def test_cards12_the_last_card_played_in_a_window_passes(table):
    """11.0: "A power must pass if it has no cards left in its hand"."""
    t = table()
    loja(t, "spain", dict(hands(), muslim=["TM-061"]), per={"muslim": {"before_battle": "held"}})
    t.play("spain", "TM-093", "ops")
    gate_closed(t)
    t.move("spain", "alhama", "loja", "castile|inf|R", 4)
    assert walk(t, "b_resp")["step"] == "b_resp" and not t.seat("muslim").passed_current_turn
    card(t, "muslim", "TM-061", add=[{"space": "loja", "power": "nasrid", "n": 4}])
    assert t.seat("muslim").passed_current_turn


NAO = next(n["id"] for n in E.mv.raw()["naos"] if n.get("power") == "portugal")


def nao_at_sea(t, held):
    set_up(t, "portugal", 2, held, per={"france": {"rains": "held"}}, cfg="never")
    gv = t.gv
    t.set(tm_markers=[m for m in gv["tm_markers"] if m.get("kind") != "nao"] + [{"kind": "nao", "id": NAO, "space": "ocean_1"}])
    t.play("portugal", "TM-043", "ops")
    gate_closed(t)
    return t.left("portugal")


def sail(t):
    return raw(t, "portugal", "POST", "/tm/move", {"from": "ocean_1", "to": "ocean_2", "picks": [{"item": {"kind": "nao", "id": NAO}}]})


def nao(t):
    return next((m["space"] for m in t.gv["tm_markers"] if m.get("kind") == "nao" and m["id"] == NAO), None)


def test_cards8_torrential_rains_against_a_nao(table, monkeypatch):
    """16.1 step 3: "declared prior to any rolls for Navigation or for exploration of the Terra Incognita"."""
    t = table()
    dice(monkeypatch, then=6)
    left = nao_at_sea(t, hands(france=["TM-059"]))
    r = sail(t)
    assert r.status_code == 200, r.text
    st = E.state(t.gv)
    assert st["kind"] == "nao_voyage" and st["step"] == "n_rains" and nao(t) == "ocean_1" and t.left("portugal") == left
    card(t, "france", "TM-059")
    assert E.state(t.gv) is None and nao(t) == "ocean_1" and not t.logs("tm_nao_voyage")
    assert t.left("portugal") == max(0, left - 3) and t.state_of("TM-059") != "in_hand"      # the move's CP and 2 lost
    assert sail(t).status_code == 400


def test_cards8_nobody_plays_it_and_the_nao_sails(table, monkeypatch):
    t = table()
    dice(monkeypatch, then=6)
    left = nao_at_sea(t, hands(france=["TM-059"]))
    sail(t)
    r = raw(t, "france", "POST", "/tm/engagement", {"action": "pass", "data": {}, "q": W.question(E.state(t.gv))})
    assert r.status_code == 200, r.text
    assert E.state(t.gv) is None and nao(t) == "ocean_2" and t.left("portugal") == left - 1, (nao(t), t.gv["tm_impulse"])


def test_cards8_nobody_holds_it_and_nothing_waits(table, monkeypatch):
    t = table()
    dice(monkeypatch, then=6)
    left = nao_at_sea(t, hands())
    assert sail(t).status_code == 200
    assert E.state(t.gv) is None and nao(t) == "ocean_2" and t.left("portugal") == left - 1


def test_cards8_the_moderator_closes_it_and_the_nao_stays(table, monkeypatch):
    t = table()
    dice(monkeypatch, then=6)
    left = nao_at_sea(t, hands(france=["TM-059"]))
    sail(t)
    r = raw(t, "moderator", "POST", "/tm/engagement", {"action": "close", "data": {}})
    assert r.status_code == 200, r.text
    assert E.state(t.gv) is None and nao(t) == "ocean_1" and t.left("portugal") == left


def test_cards11_maximilian_attacks_whatever_the_card_of_the_impulse(table, monkeypatch):
    """20.7 step 2: "at the beginning of each new impulse of the player who played the Maximilian event"."""
    from app.castle.games.tm import maximilian as MX
    rounds = []
    monkeypatch.setattr(MX, "on_impulse", lambda port, faction: rounds.append(faction))
    t = table()
    t.ready("spain", 4, hands(spain=["TM-044"]))
    board(t, cfg="never")
    t.set(tm_maximilian={"player": "spain"})
    t.play("spain", "TM-044", "ops")
    assert rounds == ["spain"]
    t = table()
    t.ready("spain", 4, hands(france=["TM-062"]))
    board(t, cfg="never")
    t.set(tm_maximilian={"player": "spain"})
    assert raw(t, "france", "POST", "/tm/response-config", {"mode": "pause", "targets": {de.TM_RESPONSE_CP: "any"}}).status_code == 200
    t.play("spain", "TM-093", "ops")
    r = raw(t, "france", "POST", "/events/witchcraft-response", {"use": True, "faction": "france"})
    assert r.status_code == 200, r.text
    assert t.left("spain") == 2 and rounds == ["spain", "spain"]


def war_at_sea(t, held):
    set_up(t, "spain", 5, held, per={"spain": {"admiralty": "held"}}, cfg="never")
    OV.setup(EventPort(t.db, t.game(), None, "t"), "spain")
    t.db.commit()
    t.play("spain", "TM-093", "ops")
    gate_closed(t)


def test_cardsa2_admiralty_in_the_ottoman_venetian_war(table, monkeypatch):
    """20.9: "The combat follows the usual rules for naval combat"; TM-047: "Play after seeing both sides rolls"."""
    t = table()
    dice(monkeypatch, then=2)
    war_at_sea(t, hands(spain=["TM-047"]))
    r = raw(t, "spain", "POST", "/tm/foreign-war", {"box": OV.BOX})
    assert r.status_code == 200, r.text
    for _ in range(6):                                                    # Arquebusiers, before the dice
        if E.state(t.gv) or not t.gv.get("tm_event"):
            break
        ev = t.gv["tm_event"]
        f = ev["form"]["fields"][0]
        t.answer(ev["asks"], **{f["key"]: ["no"]})
    st = E.state(t.gv)
    assert st["kind"] == "ov_war" and st["step"] == "n_after" and not t.logs("tm_ov_war_round")
    dice(monkeypatch, 6, 6, 6, 6, 6, then=2)
    card(t, "spain", "TM-047", side="att")
    assert E.state(t.gv) is None
    done = t.logs("tm_ov_war_round")[-1]
    assert done["christian"]["hits"] == 5 and done["ottoman_sunk"] == 2


def test_cardsa2_closed_by_the_moderator_the_round_is_settled(table, monkeypatch):
    t = table()
    dice(monkeypatch, then=2)
    war_at_sea(t, hands(spain=["TM-047"]))
    raw(t, "spain", "POST", "/tm/foreign-war", {"box": OV.BOX})
    for _ in range(6):
        if E.state(t.gv) or not t.gv.get("tm_event"):
            break
        t.answer(t.gv["tm_event"]["asks"], **{t.gv["tm_event"]["form"]["fields"][0]["key"]: ["no"]})
    assert E.state(t.gv)
    r = raw(t, "moderator", "POST", "/tm/engagement", {"action": "close", "data": {}})
    assert r.status_code == 200, r.text
    assert E.state(t.gv) is None and len(t.logs("tm_ov_war_round")) == 1


BRITTANY = "war_brittany"


def war_on_land(t, held, per, french=4):
    unit = lambda ct, n, face="R": [{"kind": "unit", "space": BRITTANY, "ctype": ct, "v": 1, "face": face} for _ in range(n)]
    set_up(t, "france", 4, held, unit("france.inf.1", french), unit("independent.reg.2-1", 3), unit("castile.inf.1", 2, "M"),
           _u("paris", "france", 2), cfg="never", per=per)
    t.play("france", "TM-121", "ops")
    gate_closed(t)
    r = raw(t, "france", "POST", "/tm/foreign-war", {"box": BRITTANY})
    assert r.status_code == 200, r.text
    assert walk(t, "b_resp")["step"] == "b_resp"


def here(t, power, face="M"):
    return sum(m["v"] for m in t.gv["tm_markers"] if m.get("space") == BRITTANY and m.get("kind") == "unit"
               and m["ctype"].startswith(power) and m.get("face") == face)


def test_cardsa3_nobles_return_home_from_a_foreign_war(table):
    """20.9: "The use of combat or response cards that affect a field battle is allowed"."""
    t = table()
    war_on_land(t, hands(muslim=["TM-053"]), {"muslim": {"before_battle": "held"}})
    mine = raw(t, "muslim", "GET", "/tm/engagement/mine").json()
    row = next(o for o in mine["nobles"]["first"] if o["space"] == BRITTANY)
    card(t, "muslim", "TM-053", remove=json.loads(row["value"]))
    assert here(t, "castile") == 1


def test_cardsa3_mercenary_militias_on_a_foreign_war_up_to_its_limit(table):
    from app.castle.games.tm.actions import FW_LIMITS
    t = table()
    war_on_land(t, hands(france=["TM-061"], muslim=["TM-053"]), {"france": {"before_battle": "held"}})
    assert walk(t, "b_resp") and "france" in E.state(t.gv)["waiting"]
    card(t, "france", "TM-061", option="add", add=[{"space": BRITTANY, "power": "france", "n": 4}])
    assert here(t, "france") == min(4, FW_LIMITS[BRITTANY][1] - 4) > 0
    t = table()
    war_on_land(t, hands(muslim=["TM-061"]), {"muslim": {"before_battle": "held"}})      # no stack of the Muslim's there
    card(t, "muslim", "TM-061", code=400, option="add", add=[{"space": BRITTANY, "power": "nasrid", "n": 4}])


# ── the CP of cards and resources ────────────────────────────────────────────

def test_oraact6_the_resource_played_early_does_not_escape_the_extra_cp(table):
    """11.0: an action repeated with a resource's CP costs 1 more, whenever the resource was played."""
    def costs(*steps, cp=4):
        st, _ = IMP.note(IMP.fresh(1, set()), 1, "spain", "ops", set(), card="A card", cp=cp)
        out = []
        for s in steps:
            if s == "resource":
                st, _ = IMP.extend(st, 1, "spain", "Gold", 4)
            else:
                out.append(IMP.cost_now(st, 1, "spain", s))
                st, _, _ = IMP.spend(st, 1, "spain", s, cp=out[-1])
        return out
    assert costs("regular", "regular", "resource", "regular", "regular") == costs("resource", *["regular"] * 4)
    assert costs("resource", "regular", "regular", "regular") == [2, 2, 3]
    assert costs("regular", "resource", "regular") == [2, 2]


def test_oraact7_a_besieged_leader_does_not_sail_to_the_canaries(table):
    from app.castle.games.tm import extensions as X
    t = table()
    besieged_malaga(t, "spain", hands())
    gv = copy.deepcopy(dict(t.gv))
    gv["tm_markers"] = [m for m in gv["tm_markers"] if m.get("id") != "isabella"] + [{"kind": "leader", "id": "isabella", "space": "seville"}]
    free = str(X.canary_moves(gv, 4))
    gv = SG.record(gv, "seville", "muslim", ["nasrid"], "spain", ["castile"], 3, 0)
    assert "isabella" in free and "isabella" not in str(X.canary_moves(gv, 4))

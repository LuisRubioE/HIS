"""TM: what playing whole games on the real page found (24 Dec 2026), each point with the
rule or the card's words it follows."""
import copy

import pytest

from app.castle import deck_engine as de
from app.castle import models as cm
from app.castle.games.common import cards as C
from app.castle.games.tm import engagement as E
from app.castle.games.tm import events as EV
from app.castle.games.tm import impulses as I
from app.castle.games.tm import naval as N
from app.castle.games.tm import piracy as P
from app.castle.games.tm import windows as W
from app.castle.games.tm import winter_home as WH
from tests.conftest import FACTIONS, tm_headlines_over
from tests.test_rules_tm_battle import _start, _units
from tests.test_rules_tm_engagement import D, _board, _walk
from tests.test_rules_tm_events import FakeCols, FakeEv, FakeHands, _cols, _field_of, _gv, _own, _play
from tests.test_rules_tm_piracy import PFake, _ship


# ── the "by an event" box of the piracy ──────────────────────────────────────

def _piracy_game(new_game, admin_api, player_api, db, cp=3):
    gid = new_game("tm")["id"]
    ms = copy.deepcopy(D["initial"]) + [_ship("portuguese")]
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": {"tm_markers": ms, "tm_board": True}})
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": {"tm_rules": {"engagement": True}}})
    tm_headlines_over(db, gid)
    if cp:
        game = db.query(cm.CastleGame).get(gid)
        de.tm_impulse_note(db, game, next(p for p in game.players if p.faction == "spain"), "ops", None, "t", cp=cp)
        db.commit()
    spain = player_api(f"p{FACTIONS['tm'].index('spain') + 1}")
    go = lambda api, ok=True: api("POST", f"/games/{gid}/tm/piracy", params={"faction": "spain"}, ok=ok,
                                  json={"zone": "portuguese", "target": "portugal", "event": True})
    return gid, spain, go


def _spent(db, gid):
    db.expire_all()
    st = db.query(cm.CastleGame).get(gid).game_variables.get("tm_impulse") or {}
    return [s["action"] for e in st.get("log") or [] for s in e.get("spent") or []]


def test_the_event_box_gives_a_player_no_free_piracy(new_game, admin_api, player_api, db):
    gid, spain, go = _piracy_game(new_game, admin_api, player_api, db)
    st = go(spain).json()["engagement"]
    assert not st.get("event") and _spent(db, gid) == ["piracy"]


def test_the_event_box_does_not_open_another_players_impulse(new_game, admin_api, player_api, db):
    _gid, spain, go = _piracy_game(new_game, admin_api, player_api, db, cp=0)
    assert go(spain, ok=False).status_code == 400


def test_the_moderator_still_does_a_piracy_by_hand(new_game, admin_api, player_api, db):
    gid, _spain, go = _piracy_game(new_game, admin_api, player_api, db)
    assert go(admin_api).json()["engagement"]["event"] and _spent(db, gid) == []


def test_the_two_muslim_cards_waive_the_piracy_markers():
    class G:
        game_type_code, current_turn = "tm", 1
        def __init__(self, gv): self.game_variables = gv
    st, _ = I.note(None, 1, "muslim", "event", set(), card="Barbary Pirates", cp=6)
    assert not de.tm_piracy_unmarked(G({"tm_impulse": st}), "muslim")
    st = I.grant(st, 1, "muslim", "Barbary Pirates", piracy_no_markers=True)
    assert de.tm_piracy_unmarked(G({"tm_impulse": st}), "muslim")
    assert not de.tm_piracy_unmarked(G({"tm_impulse": st}), "spain")
    winter = {"tm_winter_started_turn": 1, "tm_resources": {"turn": 1, "algiers": True, "done": {}}}
    assert de.tm_piracy_unmarked(G(winter), "muslim") and not de.tm_piracy_unmarked(G(winter), "spain")   # 18.1
    winter["tm_resources"]["done"] = {"algiers:muslim": True}
    assert not de.tm_piracy_unmarked(G(winter), "muslim")


# ── 11.0: the +1 CP of a repeated action ─────────────────────────────────────

@pytest.mark.parametrize("kw,cost", [(dict(card="Witchcraft"), 2), (dict(card="Tanto Monta, Monta Tanto"), 1)])
def test_a_home_cards_impulse_repeats_an_action_at_no_extra_cost(kw, cost):
    st, _ = I.note(None, 1, "spain", "ops", set(), cp=2, **kw)
    st, _e, _w = I.spend(st, 1, "spain", "assault")
    st, _w = I.extend(st, 1, "spain", "Gold", 3)
    assert I.cost_now(st, 1, "spain", "assault") == cost


# ── 14 step 8: a charge that Arquebusiers took away ──────────────────────────

def test_a_cancelled_charge_does_not_make_the_first_loss_cavalry():
    where = lambda f, t, s: {"portugal": [(f, 2, None), (f, 2, "portugal.cav.2-1")], "castile": [(t, 4, None)]}
    port, st, *_ = _start(where, dice=[1] * 4 + [6] + [1] * 7, hands={"spain": ["TM-042"]})
    card = lambda s: ("card", {"nid": "TM-042"}) if s["waiting"][0] == "spain" and not s["battle"]["cards"]["def"] else ("done", {})
    st = _walk(port, st, {"charge": ("charge", {}), "combat": card}, stop=("battle", "b_losses"))
    assert len(port.logged("tm_battle_roll")[0]["attacker"]["dice"]) == 4          # the charge's die is gone
    if st["step"] == "b_losses":
        assert not st["pending"].get("first_cav")


# ── the cards ────────────────────────────────────────────────────────────────

def test_the_war_of_tm_098_without_a_settlement_to_take():
    port = FakeCols(_cols(_gv()))
    p = _play(port, "TM-098", "portugal")
    assert [f["key"] for f in p["form"]["fields"]] == ["war"]
    assert "no unfortified opponent settlement" in port.logged("tm_event")[-1]["note"]
    assert EV.answer(port, "portugal", {}) is None                                 # "if desired"
    port = FakeCols(_cols(_gv()))
    assert _play(port, "TM-093", "portugal") is None                               # its text has no war


def test_the_raids_take_a_strategic_space_too():
    gv = _gv()
    gv["tm_markers"].append(EV.unit_marker("nasrid", "cav", "granada"))
    port = FakeHands(gv)
    p = _play(port, "TM-084", "muslim")
    opts = [o["value"] for o in _field_of(p, "space")["options"]]
    types = {D["spaces"][s]["type"] for s in opts}
    b = E.board(gv, 1)
    nas = [s for s in D["spaces"] if b.controller(s) == "nasrid"]
    near = {n for s in nas for n in E.neighbours(s, passes=True) if b.controller(n) != "nasrid"}
    assert types <= {"simple", "strategic"} and not any(E.fortified(gv, s) or E.land_at(gv, s) for s in opts)
    assert set(opts) == {n for n in near if D["spaces"][n]["type"] in ("simple", "strategic")
                         and not E.fortified(gv, n) and not E.land_at(gv, n)}


def test_consolidation_of_power_asks_france_whoever_plays_it():
    port = FakeEv(_gv())
    p = _play(port, "TM-070", "spain")
    assert EV.asks(p) == "france"
    p = EV.answer(port, "france", {"mode": "one"})
    assert EV.asks(p) == "france"
    with pytest.raises(EV.Refused):
        EV.answer(port, "spain", {"houses": ["bourbon"]})
    EV.answer(port, "france", {"houses": ["bourbon"]})
    assert port.cps == [("spain", 3)]                                              # the CP stay its player's


def test_power_of_the_crown_offers_only_the_foreign_wars_being_fought():
    def places(war):
        gv = _gv()
        if war:
            gv["tm_markers"].append({"kind": "unit", "space": "war_burgundy", "ctype": "independent.reg.2-1", "v": 1, "face": "R"})
        port = FakeHands(gv)
        _play(port, "TM-008", "france")
        p = EV.answer(port, "france", {"option": "units"})
        return {o["value"].split("|")[1] for o in _field_of(p, "u0")["options"]}
    assert not places(False) & {"war_burgundy", "war_brittany"}
    assert places(True) & {"war_burgundy", "war_brittany"} == {"war_burgundy"}


# ── 16.4 step 3: the squadrons lost are "chosen by active player" ────────────

def _two_navies():
    gv = _board()
    gv["tm_markers"] += [_ship("cadiz"), _ship("cadiz", "portugal")]
    return gv


def test_the_pirate_chooses_which_squadron_is_lost(monkeypatch):
    monkeypatch.setattr(P, "player_powers", lambda p: ("spain", "portugal"))
    port = PFake(_two_navies(), dice=[5, 1] + [1] * 8)
    st = P.start(port, "cadiz", "portugal", "spain", event=True)
    for _ in range(10):
        if not st.get("waiting") or st["step"] == "p_losses":
            break
        st = E.answer(port, st["waiting"][0], "pass", {})
    assert st["step"] == "p_losses" and st["waiting"] == ["spain"] and st["pending"]["ask"] == "n_losses" and st["pending"]["n"] == 1
    with pytest.raises(E.Refused):
        E.answer(port, "spain", "losses", {"picks": []})
    E.answer(port, "spain", "losses", {"picks": [{"cls": "portugal|ns|S", "n": 1}]})
    left = N.ships(port._gv, "cadiz")
    assert left["spain"]["S"] == 1 and not (left.get("portugal") or {}).get("S")


# ── who the table waits for ──────────────────────────────────────────────────

def _waiting(new_game, db, **gv):
    gid = new_game("tm")["id"]
    game = db.query(cm.CastleGame).get(gid)
    game.game_variables = dict(game.game_variables or {}, **gv)
    db.commit()
    return de.tm_waiting(db, game), game


def test_the_winter_names_the_players_with_something_to_do(new_game, db, monkeypatch):
    items = [{"kind": "home", "player": "spain", "actor": "spain", "done": False},
             {"kind": "home", "player": "france", "actor": "france", "done": True}]
    monkeypatch.setattr(de, "tm_resources_items", lambda g: items)
    monkeypatch.setattr(de, "tm_replacements_pending", lambda g: ["portugal"])
    w, game = _waiting(new_game, db, tm_winter_started_turn=1)
    assert w["phase"] == "Winter" and w["who"] == ["portugal", "spain"]
    monkeypatch.setattr(de, "tm_resources_items", lambda g: [])
    monkeypatch.setattr(de, "tm_replacements_pending", lambda g: [])
    w = de.tm_waiting(db, game)
    assert w["who"] == [] and w["what"] == "the end of the turn"


@pytest.mark.parametrize("war,who", [
    ({"current": "france"}, "france"),
    ({"current": "france", "step": "intervene", "cur": {"winner": "spain"}}, "spain"),
    ({"current": "spain", "step": "muslim_join"}, "muslim")])
def test_a_declaration_waits_for_who_must_answer_it(new_game, db, monkeypatch, war, who):
    from app.castle import tm_diplomacy as TD
    gid = new_game("tm")["id"]
    game = db.query(cm.CastleGame).get(gid)
    db.query(cm.CastleDiplomacyPhase).filter_by(game_id=gid).delete()
    monkeypatch.setattr(TD, "view", lambda *a, **k: {"stage": "war", "war": war})
    w = de.tm_waiting(db, game)
    assert w["phase"] == "Diplomacy" and w["who"] == [who]


def test_an_impulse_says_what_is_left_of_it(new_game, db):
    gid = new_game("tm")["id"]
    tm_headlines_over(db, gid)
    game = db.query(cm.CastleGame).get(gid)
    pl = next(p for p in game.players if p.faction == "muslim")
    de.tm_impulse_note(db, game, pl, "ops", None, "t", cp=2)
    db.commit()
    assert de.tm_waiting(db, game)["what"] == "the rest of the impulse (2 CP left)"


# ── 18.5: the plan a player starts from ──────────────────────────────────────

def test_the_first_home_key_offered_is_one_reached_without_attrition():
    s = {"stay": 0, "nearest": [], "needs_leader": [], "home": ["toledo", "seville"],
         "safe": {"toledo": False, "seville": True}, "classes": {"castile|inf|R": 3}}
    assert WH._default(copy.deepcopy(s), {}) == {"castile|inf|R": {"seville": 3}}
    s["nearest"], s["safe"]["cordoba"] = ["cordoba"], False
    assert WH._default(copy.deepcopy(s), {}) == {"castile|inf|R": {"seville": 3}}
    s["safe"]["seville"] = False                                  # nothing safe: as before
    assert WH._default(copy.deepcopy(s), {"cordoba": 1}) == {"castile|inf|R": {"cordoba": 1, "toledo": 2}}
    del s["safe"]                                                 # a stack that says nothing about it
    assert WH._default(copy.deepcopy(s), {}) == {"castile|inf|R": {"cordoba": 3}}


# ── the response windows ─────────────────────────────────────────────────────

def test_a_window_does_not_stop_for_a_card_it_would_refuse():
    st = {"step": "a_after", "battle": {"att": {"player": "spain"}, "def": {"players": ["muslim"]}}}
    assert "TM-001" in W.may_answer(st, "muslim")
    st["battle"]["def"]["players"] = ["portugal"]
    assert "TM-001" in W.fits("a_after", "muslim") and "TM-001" not in W.may_answer(st, "muslim")
    assert "TM-051" not in W.may_answer(st, "france") and "TM-051" in W.may_answer(st, "portugal")
    assert W.may_answer({"step": "rains"}, "france") == W.fits("rains", "france")


# ── the journal of a move with nobody in front ───────────────────────────────

def test_no_enemy_left_where_there_was_none():
    where = lambda f, t, s: {"portugal": [(f, 2, None)]}
    port, st, frm, to, side = _start(where, dice=[], kind="simple")
    _walk(port, st, {}, stop=("battle",))
    assert _units(port, to, "portugal") == 2
    assert not any("the enemy left" in str(d.get("result")) for d in port.logged("tm_engage_end"))


# ── 11.0: passing over the administrative limit ──────────────────────────────

def test_passing_over_the_limit_says_play_not_discard():
    why, _ = C.pass_over_admin("tm", admin=2, kept=5, court_intrigues_on_me=False, holds_card_worth_2=False)
    assert "Play 3 more before passing" in why and "iscard" not in why


# ── an observer reads the dice tray ──────────────────────────────────────────

def test_an_observer_reads_the_last_rolls(new_game, player_api, db):
    gid = new_game("tm")["id"]                                 # four seats: p5 has none
    assert player_api("p5")("GET", f"/games/{gid}/tm/last-roll").status_code == 200

"""TM: what playing whole games found, second batch (the cards' events, the impulses, the
Winter and what the page says). Each case is one finding, with its rule or its card."""
import copy
from types import SimpleNamespace

import pytest

from app.castle import deck_engine as de
from app.castle import models as cm
from app.castle.games.tm import assault as A
from app.castle.games.tm import battle as B
from app.castle.games.tm import deals as TD
from app.castle.games.tm import diplomacy as DIP
from app.castle.games.tm import engagement as E
from app.castle.games.tm import events as EV
from app.castle.games.tm import impulses as I
from app.castle.games.tm import minors as MN
from app.castle.games.tm import sieges as SG
from app.castle.games.tm.events_db import EventPort
from tests.test_rules_tm_engagement import D, _board
from tests.test_rules_tm_events import FakeEv, _gv, _own, _play
from tests.test_tm_impulse_flow import _api, _game, _hand


def _opts(p, key):
    return [o["value"] for o in next(f for f in p["form"]["fields"] if f["key"] == key)["options"]]


def _set(db, game, **gv):
    game.game_variables = dict(game.game_variables or {}, **gv)
    db.commit()


def _fresh(db, gid):
    db.expire_all()
    game = db.get(cm.CastleGame, gid)
    return game, {p.faction: p for p in game.players}


@pytest.fixture
def give(db):
    """give(game, player, code, name): that card in the player's hand. One the test catalogue
    lacks is added for the test only (the catalogue is shared by every test)."""
    added = []

    def _give(game, player, nid, name, card_type):
        card = db.query(cm.CastleCard).filter_by(game_type_code="tm", card_natural_id=nid).first()
        if card is None:
            card = cm.CastleCard(game_type_code="tm", card_natural_id=nid, name=name, card_type=card_type, deck_type="main", ops_value=2)
            db.add(card)
            db.flush()
            added.append(card.id)
        i = db.query(cm.CastleGameCardInstance).filter_by(game_id=game.id, card_id=card.id).first()
        if i is None:
            i = cm.CastleGameCardInstance(game_id=game.id, card_id=card.id, deck_type="main")
            db.add(i)
        i.state, i.held_by_player_id = "in_hand", player.id
        db.commit()
        return i
    yield _give
    db.rollback()
    for cid in added:
        ids = [i for (i,) in db.query(cm.CastleGameCardInstance.id).filter_by(card_id=cid)]
        db.query(cm.CastleActionLog).filter(cm.CastleActionLog.card_instance_id.in_(ids)).update(
            {"card_instance_id": None}, synchronize_session=False)
        db.query(cm.CastleGameCardInstance).filter_by(card_id=cid).delete(synchronize_session=False)
        db.query(cm.CastleCard).filter_by(id=cid).delete(synchronize_session=False)
    db.commit()


# ── B14: where an event's or a Home card's units may go (17.2, 2.4) ──────────

def test_event_units_do_not_go_beside_the_enemy():
    gv = _gv(castile=[("vic", 3, None)])
    _own(gv, "vic", "catalonia")
    DIP._set_relation(gv, "spain", "france", "war")
    assert "vic" not in EV.home_spaces(gv, 1, "catalonia", "france")
    clean = _gv()
    _own(clean, "vic", "catalonia")
    assert "vic" in EV.home_spaces(clean, 1, "catalonia", "france")


def test_a_shared_home_space_is_home_to_both():
    gv = _gv()
    assert "trujillo" not in EV.home_spaces(gv, 1, "castile", "spain")            # the Beltranejos hold it
    _own(gv, "trujillo", "castile")
    assert "trujillo" in EV.home_spaces(gv, 1, "castile", "spain")
    _own(gv, "algiers", "north_africa")
    assert "algiers" not in EV.home_spaces(gv, 1, "north_africa", "muslim")       # 20.2: not before the Regency
    assert "algiers" in EV.home_spaces(dict(gv, algiers_regency=True), 4, "north_africa", "muslim")     # TM-033 is a Turn 4 card


# ── B17, B18: alliances of the minors ────────────────────────────────────────

def test_a_new_ally_takes_the_minors_own_unmarked_spaces():
    """21.2 step 3: Naples city, back in Naples' own hands, goes to the new ally with the rest."""
    gv = _gv()
    for s, sp in D["spaces"].items():
        if sp.get("home") == "naples":
            _own(gv, s, "france")
    gv["tm_markers"] = [m for m in gv["tm_markers"] if not (m.get("kind") == "control" and m.get("space") == "naples")]
    b = E.board(gv, 1)
    assert b.controller("naples") == "naples"
    MN.transfer_spaces(gv["tm_markers"], b, D, "naples", "france", "spain")
    after = E.board(gv, 1)
    assert after.player_of(after.controller("naples")) == "spain" and after.player_of(after.controller("bari")) == "spain"


def test_a_minor_let_go_keeps_what_is_its_own():
    gv = _gv()
    _own(gv, "bari", "france")
    MN.transfer_spaces(gv["tm_markers"], E.board(gv, 1), D, "naples", "france", None)
    assert E.board(gv, 1).controller("bari") == "naples"


class _DealPort:
    def __init__(self, gv):
        self._gv, self.drawn = gv, []

    def gv(self): return copy.deepcopy(self._gv)
    def save_gv(self, gv): self._gv = gv
    def turn(self): return 2
    def random_give(self, *a): return 0

    def draw_to_hand(self, f, deck):
        self.drawn.append((f, deck))
        return True


def test_the_muslim_draws_a_card_when_his_new_ally_loses_the_papacy():
    """21.7 Muslim Alliance."""
    gv = {"tm_board": True, "tm_markers": copy.deepcopy(D["initial"]), "papacy_ally": "portugal"}
    DIP._set_relation(gv, "portugal", "north_africa", None)
    port = _DealPort(gv)
    rep = TD.apply(port, "portugal", "muslim", [{"kind": "alliance", "a": "portugal", "b": "north_africa"}])
    assert port.drawn == [("muslim", "main")] and any("draws a card" in n for n in rep["notes"])
    port = _DealPort(dict(gv, papacy_ally="spain"))
    TD.apply(port, "portugal", "muslim", [{"kind": "alliance", "a": "portugal", "b": "north_africa"}])
    assert not port.drawn


# ── B19: Strategic Foresight's CP and an earlier siege (15.1) ────────────────

def test_the_foresights_cp_may_assault_the_siege_of_the_impulse_before():
    st, _ = I.note(I.fresh(1, set()), 1, "muslim", "ops", set(), cp=3)
    laid = I.count_for(st, 1, "muslim", extra=True)
    st = dict(I.close(st, 1, "muslim"))
    st["log"] = st["log"] + [{"n": 2, "player": "muslim", "kind": "anticipation", "cp": 3}]
    assert I.count_for(st, 1, "muslim", extra=True) == laid + 1
    assert I.count_for(st, 1, "muslim") == 1            # TM-072 still counts cards and passes only


# ── B20: Holy War with both Muslim powers (9.4, special case b) ──────────────

def test_holy_war_may_be_declared_with_both_powers_on_one_target():
    port = FakeEv(_gv())
    p = _play(port, "TM-079", "muslim")
    both = ["nasrid|france", "north_africa|france"]
    assert set(both) <= set(_opts(p, "war")) and "both" in p["form"]["text"]
    with pytest.raises(EV.Refused):
        EV.answer(port, "muslim", {"war": ["nasrid|portugal", "north_africa|france"]})
    assert EV.answer(port, "muslim", {"war": both}) is None
    assert all(DIP.relation(port._gv, q, "france") == "war" for q in ("nasrid", "north_africa"))


def test_holy_war_with_both_powers_on_navarre_is_one_status_check():
    gv = _gv()
    gv["tm_minors"] = {"navarre": {"infl": {"muslim": 0, "portugal": 0, "spain": 2, "france": 2}}}
    gv["muley_hacen_zahara"] = True                          # 9.4: before it the Nasrids and Spain are not at war
    port = FakeEv(gv, dice=[1, 1, 1])
    p = _play(port, "TM-079", "muslim")
    p = EV.answer(port, "muslim", {"war": ["nasrid|navarre", "north_africa|navarre"]})
    who = p["asks"]
    assert len(port.logged("tm_minor_dow_resolved")) == 1
    EV.answer(port, who, {"choice": ["intervene"]})
    for q in ("nasrid", "north_africa"):                     # 21.2 step 5: the war is with Navarre's new ally
        assert DIP.relation(port._gv, q, who) == "war" and DIP.relation(port._gv, q, "navarre") is None


# ── B21: 6.2, a card played in a battle this turn is not taken back ──────────

def test_a_card_played_in_a_battle_counts_as_played(new_game, db):
    game, ps = _game(new_game, db)
    i = next(x for x in db.query(cm.CastleGameCardInstance).filter_by(game_id=game.id, deck_type="main", state="discarded")
             if not de._is_home(x.card))                    # a home card is never in that pile (6.1)
    port = EventPort(db, game, None, "t")
    mine = lambda f: next(c for c in port.discard_pile(f) if c["id"] == i.id)["mine_this_turn"]
    assert not mine("spain")
    for t in ("tm_engage_card", "tm_naval_card"):
        de._log(db, game.id, game.current_turn or 1, None, "t", t, {"player": "spain", "card": i.card.name})
    db.flush()
    assert mine("spain") and not mine("france")
    db.rollback()


# ── B22: Italian Renaissance (TM-080) ────────────────────────────────────────

def _renaissance(new_game, db):
    game, ps = _game(new_game, db)
    for f in ("muslim", "portugal", "spain"):
        spare = next(i for i in db.query(cm.CastleGameCardInstance).filter_by(game_id=game.id, deck_type="main", state="discarded")
                     if not de._is_home(i.card) and not de._is_mandatory(i.card)
                     and not I.out_of_turn_card(i.card.card_natural_id, i.card.card_type))
        spare.state, spare.held_by_player_id = "in_hand", ps[f].id
        db.flush()
    if not db.query(cm.CastleGameCardInstance).filter_by(game_id=game.id, deck_type="main", state="in_deck").first():
        next(i for i in db.query(cm.CastleGameCardInstance).filter_by(game_id=game.id, deck_type="main", state="discarded")
             ).state = "in_deck"
    de.tm_impulse_note(db, game, ps["muslim"], "event", None, "t")
    EV.on_play(EventPort(db, game, None, "t"), "TM-080", "Italian Renaissance", "muslim")
    db.commit()
    return game, ps


def test_the_new_impulse_survives_end_impulse(new_game, player_api, db):
    game, ps = _renaissance(new_game, db)
    gid, n0 = game.id, len(_hand(db, game, ps["muslim"]))
    muslim = _api(player_api, "muslim")
    r = muslim("POST", f"/games/{gid}/tm/impulse/done", params={"faction": "muslim"}).json()
    assert r["next"] == "muslim"
    game, ps = _fresh(db, gid)
    assert len(_hand(db, game, ps["muslim"])) == n0 + 1                    # the card, once the 2 CP are done
    assert _api(player_api, "spain")("GET", f"/games/{gid}/tm/waiting").json()["who"] == ["muslim"]
    st = game.game_variables["tm_impulse"]
    assert I.may_play(st, game.current_turn or 1, "muslim", set()) is None
    assert I.may_play(st, game.current_turn or 1, "portugal", set())
    de.tm_impulse_note(db, game, ps["muslim"], "ops", None, "t", cp=3)
    assert game.game_variables["tm_impulse"]["current"] == "portugal" and not EV.pending(game.game_variables)
    de.tm_end_impulse(db, game, ps["muslim"], None, "t")
    p = EV.pending(game.game_variables)
    assert p and p["nid"] == "TM-080/loyalty" and p["asks"] == "france"     # "after this impulse is completed"
    assert len(_hand(db, game, ps["muslim"])) == n0 + 1                    # one card only
    db.rollback()


def test_the_new_impulse_given_up_with_a_pass(new_game, db):
    game, ps = _renaissance(new_game, db)
    de.tm_end_impulse(db, game, ps["muslim"], None, "t")
    de.tm_impulse_note(db, game, ps["muslim"], "pass", None, "t")
    assert game.game_variables["tm_impulse"]["current"] == "portugal"
    assert EV.pending(game.game_variables)["asks"] == "france"
    db.rollback()


def test_the_renaissance_as_the_last_card_does_not_pass_its_player(new_game, db):
    game, ps = _renaissance(new_game, db)
    for i in _hand(db, game, ps["muslim"]):
        i.state, i.held_by_player_id = "discarded", None
    db.flush()
    de._auto_pass_if_hand_empty(db, game, ps["muslim"], game.current_turn or 1, None, "t")
    assert not ps["muslim"].passed_current_turn
    de.tm_end_impulse(db, game, ps["muslim"], None, "t")
    assert len(_hand(db, game, ps["muslim"])) == 1 and not ps["muslim"].passed_current_turn
    assert game.game_variables["tm_impulse"]["current"] == "muslim"
    db.rollback()


def test_an_impulse_ended_before_this_change_stays_ended():
    """A game under way: Renaissance closed by the old code, the next player's impulse."""
    st = {"turn": 1, "n": 1, "current": "portugal", "passes": 0,
          "log": [{"n": 1, "player": "muslim", "kind": "event", "cp": 2, "done": True, "grants": {"new_impulse": True}}]}
    assert I.may_play(st, 1, "portugal", set()) is None and I.may_play(st, 1, "muslim", set())


# ── B23: Albuquerque played by another player (TM-067) ───────────────────────

def test_portugal_takes_albuquerques_moves_in_anothers_impulse():
    st, _ = I.note(I.fresh(1, set()), 1, "muslim", "event", set(), card="Albuquerque")
    gv = _gv()
    gv["tm_impulse"] = st
    assert "takes now" in EV._albuq_moves(gv, FakeEv(gv))
    st = gv["tm_impulse"]
    may = lambda s, start: I.may_spend(s, 1, "portugal", "naval_move", 1, fleet="portugal", start=start)
    assert may(st, "lisbon") is None and I.may_spend(st, 1, "spain", "naval_move", 1)
    assert I.may_spend(st, 1, "portugal", "militia", 1)                     # only the moves
    st, e, w = I.spend(st, 1, "portugal", "naval_move", cp=1, fleet="portugal", start="lisbon", arrive="gulf")
    assert e["cp"] == 0 and e["free"] and not w and st["owed"]["portugal"]["naval_move"] == 1
    st, e, w = I.spend(st, 1, "portugal", "naval_move", cp=1, fleet="portugal", start="setubal", arrive="gulf")
    assert e.get("joins") and st["owed"]["portugal"]["naval_move"] == 1     # 16.1: the same Naval Move
    st, e, w = I.spend(st, 1, "portugal", "naval_move", cp=1, fleet="portugal", start="gulf", arrive="alboran")
    assert st["owed"]["portugal"]["naval_move"] == 0 and may(st, "alboran")
    assert I.budget(st, 1, "muslim")["used"] == 0                           # nobody else's CP


def test_moves_not_taken_wait_for_portugals_impulse():
    st, _ = I.note(I.fresh(1, set()), 1, "muslim", "event", set())
    st = I.close(I.owe(st, 1, "portugal", "Albuquerque", "naval_move", 2), 1, "muslim")
    st, _ = I.note(st, 1, "portugal", "ops", set(), cp=2)
    assert I.grants_of(st, 1, "portugal")["naval_move"] == 2 and "portugal" not in st["owed"]


# ── B24: the moment before the first impulse of the Action Phase ─────────────

@pytest.mark.parametrize("asked", [True, False])
def test_a_moment_before_the_first_impulse_when_the_spring_ends(new_game, player_api, db, asked):
    from app.castle import tm_spring
    game, ps = _game(new_game, db)
    gid, turn = game.id, game.current_turn or 1
    if asked:
        _api(player_api, "france")("POST", f"/games/{gid}/tm/window-config", params={"faction": "france"},
                                   json={"settings": {"impulse_start": "ask"}})
    game, ps = _fresh(db, gid)
    _set(db, game, tm_spring={"turn": turn, "stage": "troops", "order": list(I.ORDER), "idx": 0, "done": {}},
         tm_impulse=I.fresh(turn - 1, set()))                               # last turn's record
    tm_spring.skip_all(db, game, None, "t")
    g = de.tm_gate(game.game_variables, turn)
    if not asked:
        assert g is None and game.game_variables["tm_impulse"]["turn"] == turn - 1      # nothing changes
        return
    assert g["next"] == "muslim" and g["waiting"] == ["france"]
    assert not de._tm_pass_turn_free(game, game.game_variables, turn, "muslim")
    assert de.tm_gate_answer(db, game, "france")
    assert de._tm_pass_turn_free(game, game.game_variables, turn, "muslim")
    db.rollback()


# ── B25: the Espionage received must be played (TM-074) ──────────────────────

def test_the_espionage_received_is_the_first_impulse(new_game, player_api, db, give):
    game, ps = _game(new_game, db)
    gid, turn = game.id, game.current_turn or 1
    other = next(i for i in _hand(db, game, ps["muslim"])) if _hand(db, game, ps["muslim"]) else None
    esp = give(game, ps["muslim"], "TM-074", "Espionage", "event")
    if other is None:
        other = next(i for i in db.query(cm.CastleGameCardInstance).filter_by(game_id=gid, deck_type="main", state="discarded")
                     if not de._is_home(i.card) and not de._is_mandatory(i.card))
        other.state, other.held_by_player_id = "in_hand", ps["muslim"].id
    _set(db, game, tm_espionage_forced={"turn": turn, "faction": "muslim", "instance_id": esp.id})
    muslim = _api(player_api, "muslim")
    r = muslim("POST", f"/games/{gid}/cards/{other.id}/play", params={"faction": "muslim"}, json={"play_type": "ops"}, ok=False)
    assert r.status_code == 400 and "Espionage" in r.json()["detail"]
    r = muslim("POST", f"/games/{gid}/end-turn", params={"faction": "muslim", "once": True}, ok=False)
    assert r.status_code == 400 and "Espionage" in r.json()["detail"]
    game, ps = _fresh(db, gid)
    assert "Espionage" in de.tm_hand_options(db, game, ps["muslim"], [db.get(cm.CastleGameCardInstance, other.id)])[other.id]["ops"]
    muslim("POST", f"/games/{gid}/cards/{esp.id}/play", params={"faction": "muslim"}, json={"play_type": "ops"})
    game, ps = _fresh(db, gid)
    assert de.tm_forced_espionage(db, game, ps["muslim"], None, "pass") is None


# ── B26: the squadrons' way home confirmed only once they are home (18.7) ────

def test_squadrons_at_sea_are_not_confirmed_home(new_game, admin_api, player_api, db):
    gid = new_game("tm")["id"]
    ms = copy.deepcopy(D["initial"]) + [{"kind": "unit", "space": "cantabrian", "ctype": "spain.ns", "v": 1, "face": "S"}]
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": {
        "tm_board": True, "tm_markers": ms, "tm_winter_started_turn": 1}})
    r = player_api("p3")("POST", f"/games/{gid}/tm/resources/roll", params={"faction": "spain"}, ok=False, json={"key": "fleet:spain"})
    assert r.status_code == 400 and "18.7" in r.text and "Cantabrian" in r.text, r.text
    r = admin_api("POST", f"/games/{gid}/tm/resources/roll", ok=False, json={"key": "fleet:spain"})
    assert "must return to port first" not in r.text                        # the moderator may


# ── B27: what the text settles ───────────────────────────────────────────────

def test_a_relief_battles_first_loss_after_a_charge_is_cavalry():
    """14 step 8, 15.2: only the half and the split between powers are waived."""
    sid = "madrid" if "madrid" in D["spaces"] else "toledo"
    gv = _board(portugal=[(sid, 2, None), (sid, 1, "portugal.cav.2-1")], castile=[(sid, 3, None)])
    port = FakeEv(gv)
    st = {"id": 1, "to": sid, "from": "x", "mover": "portugal", "powers": ["portugal"], "battle": {
        "att": {"player": "portugal", "powers": ["portugal"]}, "def": {"players": ["spain"], "powers": ["castile"]},
        "charge": {"att": True, "def": False}, "relief": {"inside": []}, "notes": [],
        "roll": {"att": {"hits": 0, "n": 4}, "def": {"hits": 2, "n": 4}}}}
    B._casualties(port, st)
    q = st["loss_queue"][0]
    assert q["first_cav"] is True and q["half"] is False and q["split"] is False


def test_the_minors_are_resolved_in_the_declarers_order():
    from tests.test_rules_tm_ransom_war import FakePort, card
    p = FakePort(hands={"muslim": [card(1, cp=5), card(2, cp=5), card(3, cp=5)]}, dice=[1] * 12)
    st = DIP.state(p)
    if st["stage"] != "war":
        pytest.skip("this set-up starts with captives")
    want = [t for t in ("venice", "genoa", "naples", "florence") if any(
        o["by"] == "north_africa" and o["target"] == t and o["cost"] is not None for o in DIP.dow_options(p, "muslim"))][:2]
    assert want == ["venice", "genoa"]                                       # not the alphabet's order
    DIP.declare(p, "muslim", [{"by": "north_africa", "target": t} for t in want], [1, 2, 3])
    first = next(e for e in p.effects if e[0] == "log" and e[1] == "tm_minor_dow_resolved")
    assert first[2]["minor"] == DIP.NAMES["venice"]


def _reveal(new_game, db, troubled):
    gid = new_game("tm")["id"]
    game = db.get(cm.CastleGame, gid)
    ms = copy.deepcopy(D["initial"]) + [{"kind": "status", "type": "unrest", "space": s} for s in troubled]
    _set(db, game, tm_board=True, tm_markers=ms)
    inst = SimpleNamespace(card=SimpleNamespace(name="1 Regular"), state="in_hand", held_by_player_id=1)
    de._tm_reveal_resource(db, game, inst, "portugal", None, "t")
    d = db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type="tm_resource_revealed").one().action_data
    db.rollback()
    return d


def test_a_resources_unit_never_goes_into_unrest(new_game, db):
    usual = _reveal(new_game, db, [])["space"]
    sid = next(s for s, x in D["spaces"].items() if x["name"] == usual)
    assert _reveal(new_game, db, [sid])["space"] != usual
    every = [s for s, x in D["spaces"].items() if "portugal" in (x.get("home"), x.get("home2"))]
    assert "not placed" in _reveal(new_game, db, every)["effect"]


# ── D and E: what the page says ──────────────────────────────────────────────

def test_waiting_names_whom_a_winter_event_and_a_captors_roll_wait_for(new_game, db, monkeypatch):
    game, ps = _game(new_game, db)
    turn = game.current_turn or 1
    _set(db, game, tm_winter_started_turn=turn)
    assert de.tm_waiting(db, game)["phase"] == "Winter"
    _set(db, game, tm_event={"nid": "TM-027", "name": "Sixtus IV", "player": None, "asks": "france",
                             "form": {"title": "x", "fields": []}, "data": {}, "turn": turn})
    assert de.tm_waiting(db, game)["who"] == ["france"]
    gv = {k: v for k, v in game.game_variables.items() if k not in ("tm_event", "tm_winter_started_turn")}
    game.game_variables = gv
    db.commit()
    from app.castle import tm_diplomacy
    caps = [{"id": "x", "owner": "portugal", "captor": "spain", "status": "kept", "roll": None}]
    monkeypatch.setattr(tm_diplomacy, "view", lambda *a: {"stage": "ransom", "captives": caps})
    w = de.tm_waiting(db, game)
    assert w["who"] == ["spain"] and "9.3" in w["what"]
    caps[0]["status"] = "open"
    assert de.tm_waiting(db, game)["who"] == ["portugal"]


def test_before_his_card_a_player_is_told_to_play_one():
    st, _ = I.note(I.fresh(1, set()), 1, "muslim", "ops", set())
    st = I.close(st, 1, "muslim")
    assert I.may_spend(st, 1, "portugal", "militia", 1).startswith("Play a card first")
    assert "not yours" in I.may_spend(st, 1, "spain", "militia", 1)
    assert I.may_spend(I.fresh(1, set()), 1, "muslim", "militia", 1).startswith("Play a card first")


def test_an_assault_refused_says_the_fact_not_the_rule():
    sid = next(s for s, x in sorted(D["spaces"].items()) if x.get("type") in ("fortified", "key") and x.get("ports") and s != "algiers")
    gv = _board(portugal=[(sid, 3, None)])
    _own(gv, sid, "castile")
    gv = SG.record(gv, sid, "portugal", ["portugal"], None, [], 1, 1)
    gv["tm_markers"].append({"kind": "unit", "space": D["spaces"][sid]["ports"][0], "ctype": "spain.ns", "v": 1, "face": "S"})
    r = {x["code"]: x for x in A.requirements(gv, 1, sid, "portugal", ["portugal"], E.picks_of(gv, sid, ["portugal"]), 1)}
    assert not r["blockade"]["ok"] and r["blockade"]["text"].startswith("the controller has a naval unit")
    assert not r["previous"]["ok"] and "began in this same impulse" in r["previous"]["text"]


def test_a_response_card_out_of_its_moment_is_refused_and_kept(new_game, player_api, db, give):
    game, ps = _game(new_game, db)
    gid = game.id
    c = give(game, ps["spain"], "TM-058", "Strategic Foresight", "response")
    de.tm_impulse_note(db, game, ps["muslim"], "ops", None, "t", cp=3)
    db.commit()
    r = _api(player_api, "spain")("POST", f"/games/{gid}/cards/{c.id}/play", params={"faction": "spain"},
                                  json={"play_type": "event"}, ok=False)
    assert r.status_code == 400 and "moment" in r.json()["detail"]
    game, ps = _fresh(db, gid)
    assert db.get(cm.CastleGameCardInstance, c.id).state == "in_hand"
    assert I.cp_left(game.game_variables["tm_impulse"], game.current_turn or 1, "muslim") == 3
    # its moment, once it is open
    _set(db, game, tm_window_cfg={"spain": {"impulse_start": "held"}})
    de.tm_end_impulse(db, game, ps["muslim"], None, "t")
    db.commit()
    game, ps = _fresh(db, gid)
    assert de.tm_gate(game.game_variables, game.current_turn or 1)["waiting"] == ["spain"]
    assert de.tm_play_problem(db, game, ps["spain"], db.get(cm.CastleGameCardInstance, c.id).card, "main", "event") is None


def test_the_council_offers_its_card_only_with_barcelona():
    gv = _gv()
    _own(gv, "barcelona", "catalonia")
    assert _opts(_play(FakeEv(gv), "TM-009", "france"), "option") == ["a", "units"]
    gv = _gv()
    _own(gv, "barcelona", "aragon")
    assert _opts(_play(FakeEv(gv), "TM-009", "france"), "option") == ["units"]


def test_a_first_succession_names_the_ruler_replaced(new_game, db):
    game, ps = _game(new_game, db)
    game.game_variables = {k: v for k, v in (game.game_variables or {}).items() if k != "rulers"}
    de._apply_ruler_succession(db, game, 1, None, "t", faction="portugal", new_ruler="joao_ii", reason="mandatory_card")
    d = db.query(cm.CastleActionLog).filter_by(game_id=game.id, action_type="ruler_succession").one().action_data
    assert d["old_ruler"] == "afonso_v"
    db.rollback()


def test_the_automatic_victorys_standings_count_the_capture(new_game, db, monkeypatch):
    from app.castle import tm_vp
    game, ps = _game(new_game, db)
    _set(db, game, tm_board=True, tm_markers=copy.deepcopy(D["initial"]))
    for p in game.players:
        p.current_vp = 1
    db.commit()
    monkeypatch.setattr(de, "tm_autowin_players", lambda g: ["spain"])
    v = de.tm_watch_autowin(db, game, None, "t")
    assert v["standings"] == {f: tm_vp.totals(game.game_variables, game.current_turn or 1)[f] for f in v["standings"]}
    db.rollback()


def test_the_sea_dogs_line_promises_the_mapping_bonus_only():
    import inspect
    line = next(x for x in inspect.getsource(EV).splitlines() if "2 free naval moves, a Nao built" in x)
    assert "Mapping" in line and "Terra Incognita" not in line


def test_the_moments_line_names_no_cards(new_game, player_api, db):
    """D5: who has asked for the moment, and which cards exist, is nobody else's business."""
    game, ps = _game(new_game, db)
    gid = game.id
    _api(player_api, "france")("POST", f"/games/{gid}/tm/window-config", params={"faction": "france"},
                               json={"settings": {"impulse_start": "ask"}})
    game, ps = _fresh(db, gid)
    de.tm_impulse_note(db, game, ps["muslim"], "ops", None, "t", cp=3)
    de.tm_end_impulse(db, game, ps["muslim"], None, "t")
    db.commit()
    w = _api(player_api, "spain")("GET", f"/games/{gid}/tm/waiting").json()
    assert "response cards" in w["what"]
    assert not any(n in str(w) for n in ("Foresight", "Tercios", "Treachery"))


def test_a_resources_units_go_where_their_owner_says(new_game, db):
    """18.8: CASTLE puts them in a space of the best kind, and the owner may name another of it (his ruling of 25 Dec 2026)."""
    from app.castle.games.tm import events as EV
    from app.castle.games.tm.events_db import EventPort
    game = db.get(cm.CastleGame, new_game("tm")["id"])
    _set(db, game, tm_board=True, tm_markers=copy.deepcopy(D["initial"]))
    n = lambda s: sum(int(m.get("v") or 1) for m in game.game_variables["tm_markers"] if m.get("kind") == "unit" and m.get("space") == s
                      and m.get("ctype", "").startswith("portugal.inf"))
    was = {s: n(s) for s in ("lisbon", "oporto", "coimbra", "ceuta")}
    inst = SimpleNamespace(card=SimpleNamespace(name="1 Regular"), state="in_hand", held_by_player_id=1)
    de._tm_reveal_resource(db, game, inst, "portugal", None, "t")
    port = EventPort(db, game, None, "t")
    EV.pump(port)
    f, = game.game_variables["tm_event"]["form"]["fields"]
    opts = [o["value"] for o in f["options"]]
    assert set(opts) == set(was) and n(opts[0]) == was[opts[0]] + 1                  # Portugal's keys, only those
    assert EV.answer(port, "portugal", {"p0": [opts[-1]]}) is None
    assert (n(opts[0]), n(opts[-1])) == (was[opts[0]], was[opts[-1]] + 1)
    db.rollback()

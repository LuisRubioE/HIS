"""TM: the second audit's findings on the life of a card (executed, discarded, out of the game), the
Headline impulse and the CP events grant. Each test names its finding and its rule."""
import copy

import pytest

from app.castle import catalog_code, deck_engine as de, tm_vp
from app.castle import models as cm
from app.castle.games.tm import diplomacy as DIP
from app.castle.games.tm import events as EV
from app.castle.games.tm import impulses as IMP
from app.castle.routers.cards import row_fields
from tests.conftest import tm_headlines_over
from tests.seeding import FACTIONS

ROWS = {r["card_natural_id"]: r for r in catalog_code.rows("tm")}


class Table:
    """A TM game with real cards of the catalogue in it (the test catalogue has none), through HTTP."""

    def __init__(self, new_game, player_api, admin_api, db, added):
        self.db, self.added, self.admin = db, added, admin_api
        self.gid = new_game("tm")["id"]
        self.api = {f: player_api(f"p{i + 1}") for i, f in enumerate(FACTIONS["tm"]) if f != "moderator"}

    def game(self):
        self.db.expire_all()
        return self.db.get(cm.CastleGame, self.gid)

    @property
    def gv(self):
        return self.game().game_variables

    def set(self, **kw):
        g = self.game()
        g.game_variables = dict(copy.deepcopy(g.game_variables or {}), **kw)
        self.db.commit()

    def seat(self, f):
        return next(p for p in self.game().players if p.faction == f)

    def card(self, nid, f=None, state="in_hand"):
        """The card of the catalogue, in this player's hand (or in a pile)."""
        c = self.db.query(cm.CastleCard).filter_by(game_type_code="tm", card_natural_id=nid).first()
        if c is None:
            c = cm.CastleCard(game_type_code="tm", card_natural_id=nid, **row_fields(ROWS[nid]))
            self.db.add(c)
            self.db.flush()
            self.added.append(c.id)
        i = self.db.query(cm.CastleGameCardInstance).filter_by(game_id=self.gid, card_id=c.id).first()
        if i is None:
            i = cm.CastleGameCardInstance(game_id=self.gid, card_id=c.id, deck_type=c.deck_type)
            self.db.add(i)
        i.state, i.held_by_player_id = state, self.seat(f).id if f else None
        self.db.commit()
        return i

    def state_of(self, nid):
        self.db.expire_all()
        return (self.db.query(cm.CastleGameCardInstance.state).join(cm.CastleCard)
                .filter(cm.CastleGameCardInstance.game_id == self.gid, cm.CastleCard.card_natural_id == nid).scalar())

    def call(self, f, method, path, code=200, json=None, **params):
        api = self.admin if f == "moderator" else self.api[f]
        r = api(method, f"/games/{self.gid}{path}", json=json, params={"faction": f, **params}, ok=False)
        assert r.status_code == code, (r.status_code, r.text[:400])
        return r.json()

    def play(self, f, nid, kind="event", code=200):
        i = (self.db.query(cm.CastleGameCardInstance).join(cm.CastleCard)
             .filter(cm.CastleGameCardInstance.game_id == self.gid, cm.CastleCard.card_natural_id == nid).one())
        return self.call(f, "POST", f"/cards/{i.id}/play", code, {"play_type": kind})

    def answer(self, f, code=200, **answers):
        return self.call(f, "POST", "/tm/event", code, {"answers": answers})

    def act(self, f, action, choice=None, code=200, **kw):
        return self.call(f, "POST", "/tm/actions", code, {"action": action, "choice": choice, **kw})

    def end(self, f, code=200):
        return self.call(f, "POST", "/tm/impulse/done", code)

    def move(self, f, frm, to, cls, n=1, code=200):
        return self.call(f, "POST", "/tm/move", code, {"from": frm, "to": to, "picks": [{"cls": cls, "n": n}]})

    def left(self, f):
        return (self.budget(f) or {}).get("left")

    def why(self, f, nid, kind="event"):
        """Why the hand refuses the card now, or None."""
        i = self.inst(nid)
        return de.tm_play_problem(self.db, self.game(), self.seat(f), i.card, i.deck_type, kind)

    def turn(self, n):
        self.game().current_turn = n
        self.db.query(cm.CastleGameState).filter_by(game_id=self.gid).update({"current_turn": n})
        self.db.commit()

    def ready(self, who, turn=1, hands=None):
        """The Action Phase of the turn, the impulse of `who`, these hands (every other hand empty)."""
        g = self.game()
        self.turn(turn)
        for i in self.db.query(cm.CastleGameCardInstance).filter_by(game_id=self.gid, state="in_hand"):
            i.state, i.held_by_player_id = "in_deck", None
        for p in g.players:
            p.passed_current_turn = False
        self.db.query(cm.CastleDiplomacyPhase).filter_by(game_id=self.gid).update({"status": "completed"})
        self.db.commit()
        for f, cards in (hands or {}).items():
            for n in cards:
                self.card(n, f)
        tm_headlines_over(self.db, self.gid)
        st = IMP.fresh(turn, set())
        st["current"] = who
        self.set(tm_impulse=st)

    def headlines(self, *order, turn=1):
        """The Headlines of the turn revealed through the page: (faction, headline, support) in this order."""
        self.ready(order[0][0], turn, {f: [h, s] for f, h, s in order})
        ph = self.db.query(cm.CastleHeadlinesPhase).filter_by(game_id=self.gid, turn_number=turn).one()
        ph.status, ph.current_rank, ph.extra_state = "pending", 0, {}
        self.db.commit()
        from app.castle.routers import headlines as HL
        game = self.game()
        ph = self.db.query(cm.CastleHeadlinesPhase).filter_by(game_id=self.gid, turn_number=turn).one()
        for f, h, s in order:
            hi, si = self.inst(h), self.inst(s)
            hi.state = si.state = "headlines_committed"
            ph.submissions.append(cm.CastleHeadlinesSubmission(player_id=self.seat_id(f), headline_card_instance_id=hi.id,
                                                               support_card_instance_id=si.id))
        self.db.flush()
        HL._do_reveal(self.db, game, ph)
        for sub in ph.submissions:                     # the order asked for, whatever the supports are worth
            sub.rank = 1 + [x[0] for x in order].index(sub.player.faction)
        self.db.commit()

    def seat_id(self, f):
        return next(p.id for p in self.db.get(cm.CastleGame, self.gid).players if p.faction == f)

    def inst(self, nid):
        return (self.db.query(cm.CastleGameCardInstance).join(cm.CastleCard)
                .filter(cm.CastleGameCardInstance.game_id == self.gid, cm.CastleCard.card_natural_id == nid).one())

    def headline(self, f, code=200):
        ph = self.phase()
        if code == 200 and (ph.extra_state or {}).get("rank2_outcome") == "admin_tradeoff" \
                and not ph.extra_state.get("rank2_admin_tradeoff"):           # whatever the second place's die said
            ph.extra_state = dict(ph.extra_state, rank2_admin_tradeoff="declined")
            self.db.commit()
        return self.call(f, "POST", "/tm/headlines/play-current", code, {"notes": ""})

    def phase(self):
        self.db.expire_all()
        return self.db.query(cm.CastleHeadlinesPhase).filter_by(game_id=self.gid, turn_number=self.game().current_turn).one()

    def own(self, sid, power):
        gv = copy.deepcopy(dict(self.gv))
        de._tm_set_control(gv["tm_markers"], de._tm_board_def(), sid, power)
        self.set(tm_markers=gv["tm_markers"])

    def put(self, sid, *units, clear=False):
        """units: (ctype, value[, face])."""
        ms = [m for m in copy.deepcopy(self.gv["tm_markers"])
              if not (clear and m.get("space") == sid and m.get("kind") in ("unit", "leader"))]
        ms += [{"kind": "unit", "space": sid, "ctype": u[0], "v": u[1], **({"face": u[2]} if len(u) > 2 else {})} for u in units]
        self.set(tm_markers=ms)

    def budget(self, f):
        return IMP.budget(self.gv.get("tm_impulse"), self.game().current_turn, f)

    def impulse(self):
        return IMP.impulse_of(self.gv.get("tm_impulse"), self.game().current_turn) or {}

    def logs(self, kind):
        self.db.expire_all()
        return [d for (d,) in self.db.query(cm.CastleActionLog.action_data).filter_by(game_id=self.gid, action_type=kind)
                .order_by(cm.CastleActionLog.sequence_number)]


@pytest.fixture
def table(new_game, player_api, admin_api, db):
    added = []
    made = []

    def make():
        made.append(Table(new_game, player_api, admin_api, db, added))
        return made[-1]
    yield make
    db.rollback()
    for cid in added:                  # the catalogue is shared by every test
        ids = [i for (i,) in db.query(cm.CastleGameCardInstance.id).filter_by(card_id=cid)]
        db.query(cm.CastleActionLog).filter(cm.CastleActionLog.card_instance_id.in_(ids)).update(
            {"card_instance_id": None}, synchronize_session=False)
        db.query(cm.CastleHeadlinesSubmission).filter(
            cm.CastleHeadlinesSubmission.headline_card_instance_id.in_(ids)
            | cm.CastleHeadlinesSubmission.support_card_instance_id.in_(ids)).delete(synchronize_session=False)
        db.query(cm.CastleShownCard).filter(cm.CastleShownCard.card_instance_id.in_(ids)).delete(synchronize_session=False)
        db.query(cm.CastleGameCardInstance).filter_by(card_id=cid).delete(synchronize_session=False)
        db.query(cm.CastleCard).filter_by(id=cid).delete(synchronize_session=False)
    db.commit()


# ── where a card goes when its event cannot happen, or its "Remove ... if" is not met (6.2) ──

def test_cisneros_with_isabella_alive_crowns_nobody(table):          # REGC-1, EV2-2
    t = table()
    t.ready("muslim", 5, {"muslim": ["TM-037", "TM-055"]})
    rulers = dict(t.gv.get("rulers") or {})
    assert t.play("muslim", "TM-037")["state"] == "discarded"
    tm_vp._record(t.db, t.game(), 5, None, "t")
    t.db.commit()
    assert (t.gv.get("rulers") or {}).get("spain") == rulers.get("spain") != "cardinal_cisneros"
    assert not t.gv.get("cisneros_regent") and DIP.relation(t.gv, "spain", "north_africa") != "war"
    assert t.budget("muslim")["left"] == 3                            # a Mandatory Event's CP all the same (the design, 51)
    # Isabella dies: 18.1 of Turn 6 still executes it
    t.set(rulers=dict(t.gv.get("rulers") or {}, spain="ferdinand_ii"))
    g = t.game()
    de._tm_process_forced_cards(t.db, g, 6, None, "t")
    t.db.commit()
    assert t.state_of("TM-037") == "removed" and t.gv["rulers"]["spain"] == "cardinal_cisneros"
    assert t.gv.get("cisneros_regent")


def test_cisneros_as_a_headline_with_isabella_alive(table):           # EV2-2
    t = table()
    t.headlines(("muslim", "TM-037", "TM-055"), ("france", "TM-081", "TM-093"), turn=5)
    t.headline("muslim")
    assert t.state_of("TM-037") == "discarded"
    assert (t.gv.get("rulers") or {}).get("spain") != "cardinal_cisneros"


def test_cisneros_with_isabella_dead_is_played_as_ever(table):
    t = table()
    t.ready("spain", 6, {"spain": ["TM-037", "TM-055"]})
    t.set(rulers=dict(t.gv.get("rulers") or {}, spain="ferdinand_ii"))
    assert t.play("spain", "TM-037")["state"] == "removed"
    assert t.gv["rulers"]["spain"] == "cardinal_cisneros" and t.gv["cisneros_regent"]


def test_cisneros_opens_the_naval_battle_of_a_new_war(table):         # REGC-6 (9.4)
    from app.castle.games.tm import engagement as E
    t = table()
    t.ready("spain", 6, {"spain": ["TM-037", "TM-055"]})
    t.set(rulers=dict(t.gv.get("rulers") or {}, spain="ferdinand_ii"),
          tm_markers=[m for m in t.gv["tm_markers"] if not (m.get("kind") == "piece" and m.get("type") == "allied"
                                                          and m.get("space") == DIP._slot("spain", "north_africa"))])
    t.put("alboran", ("spain.ns", 1), ("spain.ns", 1), ("north_africa.ns", 1), ("north_africa.ns", 1))
    assert DIP.relation(t.gv, "spain", "north_africa") != "war"
    t.play("spain", "TM-037")
    assert (E.state(t.gv) or {}).get("kind") == "naval" or t.gv.get("tm_sea_wars")


def test_tordesillas_without_the_peace_goes_to_the_discard_pile(table):         # EV2-9
    t = table()
    t.ready("france", 3, {"france": ["TM-031", "TM-055"]})
    assert t.play("france", "TM-031")["state"] == "discarded"
    assert t.budget("france")["left"] == 3
    t.ready("france", 4, {"france": ["TM-031", "TM-055"]})
    t.set(peace_alcacovas=True)
    assert t.play("france", "TM-031")["state"] == "removed"


def test_boabdil_not_crowned_goes_to_the_discard_pile(table):         # EV2-11
    t = table()
    t.ready("france", 3, {"france": ["TM-025", "TM-055"]})
    assert t.play("france", "TM-025")["state"] == "discarded"


def test_boabdil_crowned_stays_on_the_player_card(table):
    t = table()
    t.ready("france", 4, {"france": ["TM-025", "TM-055"]})
    t.set(rulers=dict(t.gv.get("rulers") or {}, muslim="el_zagal"))
    t.own("granada", "castile")
    assert t.play("france", "TM-025")["state"] == "in_play"
    assert t.gv["rulers"]["muslim"] == "boabdil"


def test_the_canary_cards_are_discarded_and_shuffled_again(table):    # EV1-2, EV6-1
    t = table()
    t.ready("france", 2, {"france": ["TM-019", "TM-111", "TM-055"]})
    assert t.play("france", "TM-019")["state"] == "discarded"
    t.end("france")
    st = dict(t.gv["tm_impulse"], current="france")
    t.set(tm_impulse=st)
    assert t.play("france", "TM-111")["state"] == "discarded"        # Bencomo was not on the map
    t.ready("france", 3, {"france": ["TM-111", "TM-055"]})
    assert t.play("france", "TM-111")["state"] == "removed"          # now he was


def test_the_canary_cards_an_older_game_left_on_the_table_come_back(table):
    t = table()
    t.ready("france", 2, {})
    for nid in ("TM-019", "TM-111", "TM-025"):
        t.card(nid, None, "in_play")
    t.card("TM-016", None, "in_play")                                 # a foreign war stays until it ends
    ids = {i.card.card_natural_id for i in de._tm_events_left_on_the_table(t.db, t.game(), 2)}
    assert ids == {"TM-019", "TM-111", "TM-025"}
    t.set(rulers=dict(t.gv.get("rulers") or {}, muslim="boabdil"))
    ids = {i.card.card_natural_id for i in de._tm_events_left_on_the_table(t.db, t.game(), 2)}
    assert ids == {"TM-019", "TM-111"}


def test_island_peoples_pride_leaves_when_no_canary_space_is_independent(table):         # EV1-19
    t = table()
    t.ready("spain", 2, {"spain": ["TM-019", "TM-055"]})
    for s in EV.CANARIES:
        t.own(s, "castile")
        t.put(s, clear=True)
    t.put("telde", ("castile.inf.1", 1, "R"))
    assert t.play("spain", "TM-019")["state"] == "removed"


def test_bencomo_as_a_headline_with_acentejo_taken_gives_no_cp(table):          # EV6-6
    t = table()
    t.ready("spain", 2, {})
    t.headlines(("spain", "TM-111", "TM-055"), ("france", "TM-081", "TM-093"), turn=2)
    t.own("acentejo", "castile")
    t.headline("spain")
    assert t.state_of("TM-111") == "discarded"
    assert not (t.phase().extra_state or {}).get("waiting")          # no CP: the next rank


def test_a_voyage_headline_without_a_nao_gives_no_cp_nor_leaves_the_game(table):         # EV6-7
    t = table()
    t.headlines(("france", "TM-121", "TM-055"), ("muslim", "TM-126", "TM-093"), turn=5)
    t.set(tm_markers=[m for m in t.gv["tm_markers"] if m.get("kind") != "nao"])
    t.headline("france")
    assert t.state_of("TM-121") == "discarded" and not (t.phase().extra_state or {}).get("waiting")
    t.headline("muslim")
    assert t.state_of("TM-126") == "discarded" and not (t.phase().extra_state or {}).get("waiting")


# ── a card only discarded has not happened; one forced in the Winter has ─────

@pytest.mark.parametrize("nid,flag", [("TM-033", "algiers_regency"), ("TM-037", "cisneros_regent")])
def test_a_fourth_place_headline_has_not_happened(table, nid, flag):  # EV2-1 (10)
    t = table()
    t.headlines(("muslim", "TM-081", "TM-055"), ("portugal", "TM-093", "TM-058"), ("spain", "TM-084", "TM-060"),
                ("france", nid, "TM-053"), turn=4)                    # France's 2 CP: the fourth place
    assert t.inst(nid).state == "discarded" and t.inst(nid).played_at
    tm_vp._record(t.db, t.game(), 4, None, "t")
    t.db.commit()
    assert not t.gv.get(flag)


def test_overseas_voyages_discarded_or_forced(table):                 # EV2-1, EV2-8 (18.7)
    t = table()
    t.ready("france", 4, {"france": ["TM-028"]})
    de.discard_from_hand(t.db, t.game(), t.seat("france"), t.inst("TM-028"), None, "t")
    t.db.commit()
    assert not de.tm_event_happened(t.db, t.game(), "TM-028")
    assert not de.tm_fleet_flags(t.db, t.game(), "spain")["overseas_turn"]
    de._tm_process_forced_cards(t.db, t.game(), 4, None, "t")
    t.db.commit()
    assert de.tm_event_happened(t.db, t.game(), "TM-028")
    assert de.tm_fleet_flags(t.db, t.game(), "spain")["overseas_turn"]
    t.turn(5)
    assert not de.tm_fleet_flags(t.db, t.game(), "spain")["overseas_turn"]        # only that turn's Winter


# ── the Headline is a normal impulse for resolving its event (10) ─────────────

def _end_headline(t, f, code=200):
    return t.call(f, "POST", "/tm/headlines/end-impulse", code)


@pytest.mark.parametrize("nid,option", [("TM-011", None), ("TM-067", "nao")])
def test_the_free_naval_moves_of_a_headline(table, nid, option):      # EV1-3, EV4-5
    t = table()
    t.headlines(("portugal", nid, "TM-055"), ("france", "TM-081", "TM-093"), turn=3)
    t.put("lisbon", ("portugal.ns", 1, "S"), clear=True)
    t.headline("portugal")
    while EV.pending(t.gv):
        p = EV.pending(t.gv)
        t.answer(EV.asks(p), **{f["key"]: [option] if f["key"] == "option" and option else
                                [o["value"] for o in f["options"][:f.get("min") or 0]] for f in p["form"]["fields"]})
    assert (t.phase().extra_state or {}).get("waiting") == "portugal"
    assert IMP.free_moves(t.gv["tm_impulse"], 3, "portugal") == 2
    t.move("portugal", "lisbon", "cadiz", "portugal|ns|S")
    assert IMP.free_moves(t.gv["tm_impulse"], 3, "portugal") == 1
    _end_headline(t, "portugal")                                      # what is left may be let go
    assert not (t.phase().extra_state or {}).get("waiting")


def test_the_guanches_move_in_a_headline(table):                      # EV1-A2, EV5-6
    from app.castle.games.tm import engagement as E
    t = table()
    t.headlines(("france", "TM-104", "TM-055"), ("spain", "TM-081", "TM-093"), turn=2)
    t.headline("france")
    assert t.impulse()["kind"] == "headline" and E.guanche_player(t.gv) == "france"
    src = next(m["space"] for m in t.gv["tm_markers"] if m.get("ctype") == "guanche.reg.1")
    api = t.call("france", "GET", "/tm/move-targets", 200, **{"from": src, "picks": '[{"cls": "guanche|reg|", "n": 1}]'})
    assert "targets" in api                                           # not refused as somebody else's piece


def test_the_admin_points_are_decided_before_the_event(table):        # RULA-9
    t = table()
    t.headlines(("france", "TM-081", "TM-055"), ("spain", "TM-084", "TM-093"), ("portugal", "TM-083", "TM-053"), turn=2)
    ph = t.phase()
    ph.current_rank, ph.extra_state = 2, {"rank2_d6": 4, "rank2_outcome": "admin_tradeoff"}
    t.db.commit()
    assert "Admin" in t.headline("spain", 400)["detail"]
    t.call("spain", "POST", "/tm/headlines/admin-tradeoff", 200, {"accept": False})
    t.headline("spain")
    # an older game, played before deciding: too late
    ph = t.phase()
    ph.extra_state = {"rank2_d6": 4, "rank2_outcome": "admin_tradeoff"}
    t.db.commit()
    t.call("spain", "POST", "/tm/headlines/admin-tradeoff", 400, {"accept": True})


def _retrieve(t, headline=False):
    if headline:
        t.headline("spain")
    else:
        t.play("spain", "TM-005")
    t.answer("spain", option=["retrieve"])


def test_tanto_monta_as_a_headline(table):                            # EV1-A1, RULA-3, EV1-6
    t = table()
    t.headlines(("spain", "TM-005", "TM-055"), ("france", "TM-081", "TM-093"), ("portugal", "TM-083", "TM-053"),
                ("muslim", "TM-084", "TM-061"), turn=3)
    t.card("TM-108", None, "discarded")
    t.card("TM-008", "france")
    _retrieve(t, headline=True)
    p = EV.pending(t.gv)
    assert [o["value"] for o in p["form"]["fields"][0]["options"]] == [str(t.inst("TM-108").id)]
    t.answer("spain", card=[str(t.inst("TM-108").id)])
    assert EV.pending(t.gv) is None and t.state_of("TM-108") == "in_hand"      # France is not asked: a headline is not cancelled


def test_response_cards_in_the_headline_phase(table):                 # EV3-2 (6.1)
    t = table()
    t.headlines(("spain", "TM-018", "TM-055"), ("france", "TM-081", "TM-093"), turn=4)
    t.card("TM-061", "france")
    t.card("TM-045", "france")
    assert "6.1" in t.play("france", "TM-061", code=400)["detail"]    # no event is being executed
    t.play("france", "TM-045", code=400)
    t.headline("spain")
    while EV.pending(t.gv):
        t.call("moderator", "POST", "/tm/event", 200, {"action": "skip", "answers": {}})
    assert t.left("spain") == 3
    assert t.why("france", "TM-061") is None and t.why("france", "TM-045")
    assert t.why("france", "TM-061", "ops")
    t.play("france", "TM-061")
    assert t.impulse()["player"] == "spain" and t.left("spain") == 3


def test_a_treaty_does_not_extend_a_headline_nor_a_cancelled_impulse(table):      # RULA-5, RULA-1
    t = table()
    t.headlines(("france", "TM-018", "TM-055"), ("spain", "TM-081", "TM-093"), turn=4)
    t.headline("france")
    body = {"payment": None}
    assert "never extended" in t.call("france", "POST", "/tm/barcelona", 400, body)["detail"]
    t.ready("france", 4, {"france": ["TM-083", "TM-055"], "spain": ["TM-081"]})
    t.play("france", "TM-083", "ops")
    gv = t.gv
    t.set(tm_impulse=IMP.no_extension(gv["tm_impulse"], 4, "france", "Witchcraft"))
    assert "Witchcraft" in t.call("france", "POST", "/tm/barcelona", 400, body)["detail"]


# ── who gets the CP of an event (11.0: "the player listed on the card resolves the action") ──

def test_algiers_regency_gives_its_cp_to_the_muslim(table):           # EV2-3
    t = table()
    t.ready("france", 4, {"france": ["TM-033", "TM-055"], "muslim": ["TM-081"], "spain": ["TM-083"]})
    t.play("france", "TM-033")
    assert t.budget("muslim")["total"] == 6 and t.left("muslim") == 6 and t.budget("france") is None
    assert "wait" in t.why("france", "TM-055", "ops")
    t.act("muslim", "militia", "fez|n", 400)                         # naval moves and piracy only
    t.put("algiers", ("north_africa.ns", 1, "C"))
    t.move("muslim", "algiers", "alboran", "north_africa|ns|C", code=200)
    assert t.left("muslim") == 5
    t.end("france", 400)                                              # not his to end
    t.end("muslim")
    assert t.budget("france")["left"] == 3 and t.impulse()["player"] == "france"     # a Mandatory Event's
    assert t.logs("tm_impulse_done")[-1]["next"] == "france"
    t.end("france")
    assert t.gv["tm_impulse"]["current"] == "muslim"
    t.play("muslim", "TM-081")                                        # his own impulse of the round is untouched


def test_algiers_regency_as_a_headline(table):                        # EV2-3
    t = table()
    t.headlines(("france", "TM-033", "TM-055"), ("spain", "TM-081", "TM-093"), turn=4)
    t.headline("france")
    assert t.left("muslim") == 6 and (t.phase().extra_state or {}).get("waiting") == "france"
    assert "Muslim" in _end_headline(t, "france", 400)["detail"]
    assert de.tm_waiting(t.db, t.game())["who"] == ["muslim"]
    assert t.call("muslim", "GET", "/tm/actions")["budget"]["left"] == 6
    t.put("algiers", ("north_africa.ns", 1, "C"))
    t.move("muslim", "algiers", "alboran", "north_africa|ns|C")
    assert t.left("muslim") == 5
    t.end("muslim")
    assert t.left("france") == 3
    _end_headline(t, "france")
    assert not (t.phase().extra_state or {}).get("waiting") and t.phase().current_rank == 2


def test_the_muslim_plays_algiers_regency_as_ever(table):
    t = table()
    t.ready("muslim", 4, {"muslim": ["TM-033", "TM-055"], "spain": ["TM-083"]})
    t.play("muslim", "TM-033")
    assert t.budget("muslim")["total"] == 9 and t.impulse()["kind"] == "event"      # 6 naval and the card's own 3


@pytest.mark.parametrize("who", ["spain", "france"])
def test_holy_war_gives_its_cp_to_the_muslim(table, who):             # EV4-2
    t = table()
    t.ready(who, 2, {who: ["TM-079", "TM-055"], "muslim": ["TM-081"]})
    t.play(who, "TM-079")
    if EV.pending(t.gv):
        t.answer("muslim", war=[])
    assert t.left("muslim") == 6 and (t.impulse().get("grants") or {}).get("holy_war")
    t.end("muslim")
    assert not (t.budget(who) or {}).get("total")
    t.end(who)


def test_a_last_card_that_gives_the_muslim_cp(table):
    """The player of the card, his hand empty, passes when his own impulse ends, not while the Muslim spends."""
    t = table()
    t.ready("france", 4, {"france": ["TM-033"], "muslim": ["TM-081"], "spain": ["TM-083"]})
    t.play("france", "TM-033")
    assert not t.seat("france").passed_current_turn
    t.end("muslim")
    assert not t.seat("france").passed_current_turn
    t.end("france")
    assert t.seat("france").passed_current_turn


# ── what an impulse's CP pay for, and what extends it ─────────────────────────

def test_the_naval_cp_of_tlemcen_do_not_pay_a_land_move(table):       # EV1-8
    t = table()
    t.ready("muslim", 2, {"muslim": ["TM-012", "TM-055"]})
    t.play("muslim", "TM-055", "ops")
    st = copy.deepcopy(t.gv["tm_impulse"])
    st["log"][-1]["grants"] = {"only": ["naval_move", "piracy"], "only_label": "Barbary Pirates of Tlemcen"}
    st["log"][-1]["cp"] = 5
    t.set(tm_impulse=st)
    t.put("fez", ("north_africa.inf.1", 1, "R"), clear=True)
    r = t.move("muslim", "fez", "meknes", "north_africa|inf|R", code=400)
    assert "only for naval actions" in r["detail"] and t.left("muslim") == 5
    st["log"][-1]["extensions"] = [{"card": "x", "cp": 2}]            # with a resource's CP he may
    t.set(tm_impulse=st)
    t.move("muslim", "fez", "meknes", "north_africa|inf|R")


def test_the_words_for_the_guanches_cp():                             # EV1-23
    assert "Guanche" in IMP.only_text({"guanche_only": True, "only_label": "Island People's Pride"})
    assert "naval" in IMP.only_text({"only_label": "Barbary Pirates of Tlemcen"})


@pytest.mark.parametrize("how", ["witchcraft", "shortage"])
def test_an_impulse_no_resource_extends(table, how):                  # RULA-1, EV5-4
    t = table()
    t.ready("spain", 3, {"spain": ["TM-094", "TM-055", "TM-308"], "france": ["TM-083"]})
    if how == "shortage":
        t.play("spain", "TM-094")
        if EV.pending(t.gv):
            f = EV.pending(t.gv)["form"]["fields"][0]
            t.answer("spain", target=[f["options"][0]["value"]])
        if EV.pending(t.gv):
            t.call("moderator", "POST", "/tm/event", 200, {"action": "skip", "answers": {}})
        word = "TM-094"
    else:
        t.play("spain", "TM-055", "ops")
        t.set(tm_impulse=IMP.no_extension(t.gv["tm_impulse"], 3, "spain", "Witchcraft"))
        word = "Witchcraft"
    assert word in t.why("spain", "TM-308", "ops")
    assert word in t.play("spain", "TM-308", "ops", 400)["detail"]
    assert t.state_of("TM-308") == "in_hand"


# ── the life of a card ────────────────────────────────────────────────────────

def test_the_card_tanto_monta_retrieves_is_played_or_held(table):     # EV1-4
    for play in (True, False):
        t = table()
        t.ready("spain", 3, {"spain": ["TM-005", "TM-055"], "france": ["TM-083"]})
        t.card("TM-108", None, "discarded")
        _retrieve(t)
        t.answer("spain", card=[str(t.inst("TM-108").id)])
        assert "retrieved" in t.play("spain", "TM-055", "ops", 400)["detail"]      # that card and no other
        assert t.why("spain", "TM-108", "ops") is None and t.why("spain", "TM-108") is None
        if play:
            t.play("spain", "TM-108", "ops")
            assert t.left("spain") == int(ROWS["TM-108"]["ops_value"])
            assert t.why("spain", "TM-055", "ops")                    # still one card
        t.end("spain")
        assert t.gv["tm_impulse"]["current"] == "france"
        assert t.state_of("TM-108") == ("discarded" if play else "in_hand")


def test_ruler_falls_ill_as_a_headline(table):                        # EV5-2
    t = table()
    t.headlines(("france", "TM-090", "TM-055"), ("spain", "TM-081", "TM-093"), turn=2)
    t.headline("france")
    p = EV.pending(t.gv)
    assert {o["value"] for o in p["form"]["fields"][0]["options"]} == {"muslim", "portugal", "spain"}
    t.answer("france", target=["spain"])
    assert (t.gv.get("ruler_modifiers") or {})["spain"]["ruler_falls_ill"]
    assert de._effective_ruler(t.game(), "spain")["admin"] == 0
    assert t.phase().current_rank == 2


def test_ruler_falls_ill_only_in_its_players_impulse(table):          # EV5-3
    t = table()
    t.ready("muslim", 2, {"france": ["TM-090", "TM-055"], "muslim": ["TM-081"]})
    body = {"instance_id": t.inst("TM-090").id, "target_faction": "spain"}
    t.call("france", "POST", "/events/tm-090", 400, body)
    assert t.state_of("TM-090") == "in_hand" and not (t.gv.get("ruler_modifiers") or {}).get("spain")
    t.set(tm_impulse=dict(t.gv["tm_impulse"], current="france"))
    t.call("france", "POST", "/events/tm-090", 200, body)
    assert t.gv["ruler_modifiers"]["spain"]["ruler_falls_ill"]


def test_the_alhambra_in_an_assault_is_a_home_card_played(table):     # EV1-7
    from app.castle.games.tm.engagement_db import DbPort
    t = table()
    t.ready("muslim", 3, {"muslim": ["TM-001", "TM-002", "TM-012", "TM-055"]})
    t.set(nasrids_surrender=False, tm_hc_played_this_turn={"muslim": 1})
    g = t.game()
    applies = de._tm_hc_limit_applies(g.game_variables, "muslim")
    DbPort(t.db, g, None, "t").play_out("muslim", "TM-001")
    t.db.commit()
    assert t.gv["tm_hc_played_this_turn"]["muslim"] == 2
    assert t.inst("TM-001").held_by_player_id == t.seat_id("muslim")
    assert applies and t.state_of("TM-012") == "discarded"


def test_a_player_passed_with_no_cards_who_is_given_one_plays_on(table):      # RULA-2
    from app.castle.games.tm.events_db import EventPort
    t = table()
    t.ready("muslim", 4, {"muslim": ["TM-083"], "spain": ["TM-055", "TM-081"], "france": ["TM-093"]})
    t.play("muslim", "TM-083", "ops")
    t.end("muslim")
    assert t.seat("muslim").passed_current_turn
    t.seat("portugal").passed_current_turn = True
    t.db.commit()
    t.set(tm_impulse=dict(t.gv["tm_impulse"], current="spain"))
    t.play("spain", "TM-055", "ops")
    t.set(tm_impulse=dict(t.gv["tm_impulse"], current="spain"))
    fr = t.seat("france")
    fr.passed_current_turn = True                                     # by itself: it stays passed
    t.db.commit()
    for nid, who in (("TM-018", "muslim"), ("TM-108", "france")):
        i = t.card(nid, None, "in_deck")
        i.draw_order = -5
        t.db.commit()
        EventPort(t.db, t.game(), None, "t").draw_to_hand(who, "main")
        t.db.commit()
    assert not t.seat("muslim").passed_current_turn and t.seat("france").passed_current_turn
    assert t.gv["tm_impulse"]["current"] == "muslim"                  # after Spain's impulse, his
    t.end("spain")
    t.play("muslim", "TM-018")


def test_a_mandatory_event_received_ends_a_pass_until_the_winter(table):      # RULA-2
    from app.castle.games.tm.events_db import EventPort
    for winter in (False, True):
        t = table()
        t.ready("spain", 4, {"spain": ["TM-055"], "france": ["TM-093"]})
        t.seat("france").passed_current_turn = True
        t.db.commit()
        i = t.card("TM-018", None, "in_deck")
        i.draw_order = -5
        t.db.commit()
        if winter:
            t.set(tm_winter_started_turn=4)
        EventPort(t.db, t.game(), None, "t").draw_to_hand("france", "main")
        t.db.commit()
        assert t.seat("france").passed_current_turn is winter
        i.draw_order = None
        t.db.commit()


def test_portugal_makes_its_choices_of_albuquerque(table):            # EV4-13
    t = table()
    t.ready("spain", 4, {"spain": ["TM-067", "TM-055"], "portugal": ["TM-083"]})
    t.play("spain", "TM-067")
    assert EV.asks(EV.pending(t.gv)) == "spain"
    t.answer("spain", option=["infl"])
    assert EV.asks(EV.pending(t.gv)) == "portugal"
    t.answer("spain", 403, minor=["naples"], check=["no"])
    fields = {f["key"]: f for f in EV.pending(t.gv)["form"]["fields"]}
    t.answer("portugal", **{k: [f["options"][-1]["value"]] for k, f in fields.items()})
    assert EV.pending(t.gv) is None and t.gv["tm_impulse"]["owed"]["portugal"]["naval_move"] == 2


def test_a_nao_in_a_settlement_plays_the_voyage(table):               # RULD-A1
    t = table()
    t.ready("spain", 5, {"spain": ["TM-121", "TM-055"], "france": ["TM-083"]})
    from app.castle.games.tm import exploration as XP
    nao = next(n["id"] for n in __import__("app.castle.games.tm.moves", fromlist=["raw"]).raw()["naos"]
               if XP._owner(n["id"]) == "spain" and n["id"] not in XP.SPECIAL_NAOS)
    base = [m for m in t.gv["tm_markers"] if m.get("kind") != "nao"]
    t.set(tm_markers=base)
    assert "Nao" in t.why("spain", "TM-121")
    sid = next(s for s in ("elmina", "sao_tome", "cape_verde") if XP.settlement_zone(s))
    t.set(tm_markers=base + [{"kind": "nao", "id": nao, "space": sid}])
    assert t.why("spain", "TM-121") is None
    t.play("spain", "TM-121")
    assert [o["value"] for o in EV.pending(t.gv)["form"]["fields"][0]["options"]] == [nao]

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
    t.put("telde", ("castile.reg.1", 1))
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
    t.headlines(("muslim", "TM-081", "TM-055"), ("portugal", "TM-093", "TM-053"), ("spain", "TM-084", "TM-061"),
                ("france", nid, "TM-062"), turn=4)
    assert t.inst(nid).state != "removed"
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

"""The events of the cards (games/ie/events.py, events_cards.py, events_italy.py): every one is played from a
hand on the real map, its choices answered, and the board checked."""
import copy
import json
import pathlib
import random

import pytest
from sqlalchemy.orm.attributes import flag_modified

from app.castle import deck_engine
from app.castle import models as cm
from app.castle.games.ie import control as C
from app.castle.games.ie import end_db as END
from app.castle.games.ie import events as EV
from app.castle.games.ie import sequence as SEQ
from app.castle.games.ie import sequence_db as DB
from tests.test_ie_enforce_defaults import POWERS, SEAT, _action_game, _gv, _store

ROOT = pathlib.Path(__file__).resolve().parents[2]
BOARD = json.loads((ROOT / "frontend/castle/static/data/ie-board.json").read_text())
CAT = {c["card_natural_id"]: c for c in json.loads((ROOT / "backend/app/castle/games/ie/catalog.json").read_text())}
EV._load()
CARDS = sorted(n for n in EV.HANDLERS if n.startswith("IE-") and n < "IE-300")      # the GW deck: test_ie_events_gw.py
OWNER = {"IE-001": "germany", "IE-002": "germany", "IE-003": "uk", "IE-004": "uk", "IE-005": "france", "IE-006": "france",
         "IE-007": "austria", "IE-008": "austria", "IE-009": "russia", "IE-010": "russia", "IE-011": "ottoman",
         "IE-012": "ottoman"}


class Bench:
    """A game in the Action Phase with the map in play; the dice are set, the answers given or drawn."""

    def __init__(self, new_game, admin_api, player_api, db, monkeypatch, seed=0):
        self.gid = _action_game(new_game, admin_api, player_api)
        self.db, self.api, self.admin = db, player_api, admin_api
        self.rnd = random.Random(seed)
        self.dice = []
        self.asked = []
        gv = _gv(db, self.gid)
        gv.update(ie_board=True, ie_markers=copy.deepcopy(BOARD["initialMarkers"]))
        _store(db, self.gid, gv)
        me = self

        class Rng:
            def die(self, sides=6, why=""):
                return me.dice.pop(0) if me.dice else me.rnd.randint(1, sides)

            def dice(self, n, sides=6, why=""):
                return [self.die(sides, why) for _ in range(n)]

            def choice(self, xs, **kw):
                return me.rnd.choice(list(xs))
        monkeypatch.setattr(END, "_rng", lambda db, game: Rng())
        from app.castle import rng as R
        real = R.rng_for

        def rng_for(db, game):
            r = real(db, game)
            r2 = Rng()
            r.die, r.dice = r2.die, r2.dice
            return r
        monkeypatch.setattr(R, "rng_for", rng_for)

    # the board
    @property
    def ms(self):
        self.db.expire_all()
        return _gv(self.db, self.gid)["ie_markers"]

    def board(self, fn):
        gv = _gv(self.db, self.gid)
        ms = copy.deepcopy(gv["ie_markers"])
        r = fn(ms)
        gv["ie_markers"] = r if r is not None else ms
        _store(self.db, self.gid, gv)

    def gv(self, **kw):
        gv = _gv(self.db, self.gid)
        gv.update(kw)
        _store(self.db, self.gid, gv)

    def put(self, t, space, face=0, **kw):
        self.board(lambda ms: ms.append(dict({"kind": "piece", "type": t, "space": space}, **({"face": face} if face else {}), **kw)))

    def drop(self, t, space=None):
        self.board(lambda ms: [m for m in ms if not (m["type"] == t and (space is None or m["space"] == space))])

    def at(self, space, t=None):
        return [m for m in self.ms if m["space"] == space and (t is None or m["type"] == t)]

    def ctl(self):
        return C.Control(self.ms, C.real())

    def track(self, t):
        m = next((m for m in self.ms if m["type"] == t), None)
        return m["space"].rsplit(".", 1)[1] if m else None

    # the cards
    def give(self, power, nid, state="in_hand"):
        p = next(x for x in self.db.get(cm.CastleGame, self.gid).players if x.faction == power)
        c = CAT[nid]
        card = self.db.query(cm.CastleCard).filter_by(game_type_code="ie", card_natural_id=nid).first()
        if card is None:
            card = cm.CastleCard(game_type_code="ie", card_natural_id=nid, name=c["name"], card_type=c.get("type"),
                                 deck_type="main", ops_value=c.get("ops_value"), available_from_turn=99,
                                 mandatory_event=(c.get("type") == "mandatory"), description=c.get("description"))
            self.db.add(card)
            self.db.flush()
        self.db.query(cm.CastleGameCardInstance).filter_by(game_id=self.gid, card_id=card.id).delete()
        if nid in OWNER and state == "in_hand":            # 11.2: one Home Card a turn
            for x in self.db.query(cm.CastleGameCardInstance).filter_by(game_id=self.gid, held_by_player_id=p.id, state="in_hand"):
                if deck_engine._is_home(x.card):
                    x.state = "in_deck"
        i = cm.CastleGameCardInstance(game_id=self.gid, card_id=card.id, deck_type="main", turn_entered=1, state=state,
                                      held_by_player_id=p.id if state == "in_hand" else None)
        self.db.add(i)
        self.db.commit()
        return i.id

    def turn_of(self, power):
        gv = _gv(self.db, self.gid)
        gv["ie_seq"]["impulse"]["active"] = power
        _store(self.db, self.gid, gv)

    def play(self, power, nid, ok=True, how="event"):
        self.turn_of(power)
        iid = self.give(power, nid)
        return self.api(SEAT[power])("POST", f"/games/{self.gid}/cards/{iid}/play", params={"faction": power},
                                     json={"play_type": how}, ok=ok)

    def menu(self, power):
        return self.api(SEAT[power])("GET", f"/games/{self.gid}/ie/impulse/menu", params={"faction": power}).json()

    def act(self, power, kind, ok=True, **args):
        return self.api(SEAT[power])("POST", f"/games/{self.gid}/ie/action", params={"faction": power},
                                     json={"kind": kind, "args": args}, ok=ok)

    def choices(self):
        self.db.expire_all()
        return END.choices(self.db.get(cm.CastleGame, self.gid))

    def answer(self, pick, who=None, card=None, ok=True):
        c = next(c for c in self.choices() if who is None or c["who"] == who)
        self.asked.append(c)
        assert who is None or c["who"] == who, c
        return self.act(c["who"], "end_choice", ok=ok, id=c["id"], picks=[pick] if isinstance(pick, str) else pick,
                        **({"card": card} if card else {}))

    def through(self, *picks):
        """Every choice answered: the picks given, in order, then drawn at random."""
        picks = list(picks)
        for _ in range(200):
            res = (_gv(self.db, self.gid).get("ie_alliance_res") or {}).get("pending")
            if res:
                self.admin("POST", f"/games/{self.gid}/ie/alliance-resolution", json={"choice": self.rnd.choice(res["ask"])})
                continue
            cs = self.choices()
            if not cs:
                for p in self.db.get(cm.CastleGame, self.gid).players:      # IE-022: the National Goals' own page
                    if (p.extra_state or {}).get("pending_new_admin"):
                        p.extra_state = {k: v for k, v in p.extra_state.items() if k != "pending_new_admin"}
                        self.db.commit()
                        self.act(p.faction, "event_resolved", ok=None)
                        EV.nudge(self.db, self.db.get(cm.CastleGame, self.gid), None, "test")
                        self.db.commit()
                return
            c = cs[0]
            self.asked.append(c)
            args = {}
            if picks and picks[0] in [o["id"] for o in c["options"]]:
                pick = [picks.pop(0)]
            else:
                pick = [o["id"] for o in self.rnd.sample(c["options"], c.get("pick") or 1)]
            if c.get("card") and pick == ["card"]:
                cards = self.menu(c["who"])["event_cards"].get(c["id"]) or []
                if cards:
                    args["card"] = self.rnd.choice(cards)["id"]
                else:
                    pick = ["no"]
            assert c["who"] != "moderator", c
            self.act(c["who"], "end_choice", id=c["id"], picks=pick, **args)
        raise AssertionError(f"The event does not end: {self.asked[-3:]}")

    def waiting(self):
        self.db.expire_all()
        return EV.waiting(self.db.get(cm.CastleGame, self.gid))

    def lines(self):
        self.db.expire_all()
        return [(r.action_data or {}).get("text") for r in self.db.query(cm.CastleActionLog).filter_by(
            game_id=self.gid, action_type="ie_event").order_by(cm.CastleActionLog.sequence_number)]


@pytest.fixture
def bench(new_game, admin_api, player_api, db, monkeypatch):
    return Bench(new_game, admin_api, player_api, db, monkeypatch)


def sane(ms):
    """What no event may leave: more counters than there are (4.2), a counter with a face it has not, a place that is
    not on the boards, two controls in one space."""
    b = C.real()
    places = set(b.spaces) | {x["id"] for x in BOARD["boxes"]} | {s["id"] for p in BOARD["panels"] for s in p["slots"]} \
        | set(b.seas) | {x["id"] for x in BOARD.get("seas") or []}
    n = {}
    for m in ms:
        pc = b.pieces.get(m["type"])
        assert pc, m
        n[m["type"]] = n.get(m["type"], 0) + 1
        assert m["space"] in places or m["space"].split(".")[0] in ("pd", "mpit", "gw", "wtt", "vp", "turn"), m
        assert 0 <= int(m.get("face") or 0) < max(1, len(pc.get("faces") or pc.get("images") or [1] * 12)), (m, pc)
    for t, k in n.items():
        c = b.pieces[t].get("count")
        if c and b.group({"type": t}) not in ("marker", "influence", "diplomacy"):
            assert k <= int(c), (t, k, c)
    for s in b.spaces:
        own = [m for m in ms if m["space"] == s and (b.group(m) in ("minor_control", "imp")
                                                     or (b.group(m) == "influence" and m.get("face")))]
        assert len(own) <= 1, own


@pytest.mark.parametrize("nid", CARDS)
def test_every_event_resolves_and_leaves_the_board_sane(nid, new_game, admin_api, player_api, db, monkeypatch):
    for seed in range(2):
        b = Bench(new_game, admin_api, player_api, db, monkeypatch, seed)
        # a busier board than the set-up's: the later events have something to work on
        if seed:
            for s in ("shandong", "shanghai"):
                b.put("germany_infl", s, 1)
            b.put("france_infl", "guangzhou", 1)
            b.put("uk_infl", "south_africa", 1) if b.ctl().owner("south_africa") is None else None
            b.put("russia_infl", "central_asia", 1) if b.ctl().owner("central_asia") is None else None
            b.put("pacification", "algeria") if not b.at("algeria", "pacification") else None
            b.put("france_infl", "morocco", 1) if b.ctl().owner("morocco") is None else None
            b.put("m_japan_sq", "japan")
            b.gv(dual_monarchy_played=True)
        p = OWNER.get(nid) or CAT[nid].get("faction") or "austria" if nid != "IE-102" else "germany"
        p = p if p in POWERS else "austria"
        r = b.play(p, nid, ok=None)
        if r.status_code != 200:
            assert "not for" in r.text or "see the card" in r.text, r.text
            continue
        b.through()
        assert not b.waiting(), nid
        gv = _gv(db, b.gid)
        sane(gv["ie_markers"])
        assert b.lines() or gv.get("great_war") or nid in ("IE-022",), nid
        assert not [x for x in b.lines() if x and ("resolved by hand" in x or "None" in x)], b.lines()

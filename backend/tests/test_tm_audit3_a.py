"""TM: the third audit of December 2026, the open questions: while something is asked (an event's form,
the losses to the Plague, a retreat, a battle, a card that waits for Witchcraft) nothing else happens
on the board and nothing closes, and whoever is asked can always answer (games/tm/open_questions.py)."""
import copy
import itertools

import pytest

from app.castle import deck_engine as de, models as cm
from app.castle.games.tm import engagement as E
from app.castle.games.tm import events as EV
from app.castle.games.tm import extensions as X
from app.castle.games.tm import impulses as IMP
from app.castle.games.tm import naval as N
from app.castle.games.tm import open_questions as OQ
from app.castle.games.tm import plague as PL
from app.castle.games.tm import sieges as SG
from app.castle.games.tm import windows as W
from tests.conftest import tm_headlines_over
from tests.test_tm_audit2_f import SEATS, card, dice
from tests.test_tm_audit_move import _gv, _lead, _ship, _status, _u

FOUR = ("muslim", "portugal", "spain", "france")
NAMES = {"TM-055": ("Sabotaged Port Entrance", "response"), "TM-061": ("Mercenary Militias", "response"), "TM-062": ("Witchcraft", "response"),
         "TM-024": ("Tribal Insurrection", "event"), "TM-097": ("War Preparations", "event"), "TM-086": ("Poisoned Wine", "event")}
R = lambda p, n=1, k="inf|R": {"cls": f"{p}|{k}", "n": n}
CAV = lambda p, n=1: R(p, n, "cav|")
LEAD = lambda lid: {"item": {"kind": "leader", "id": lid}}
MIL = lambda sid, p, n: [dict(x, face="M") for x in _u(sid, p, n)]


class T:
    """A game with the pieces asked for on the map, through its routes and with the rules enforced."""
    def __init__(self, new_game, admin_api, player_api, db, gv, turn=4, who="spain", cp=6, hands=None, **kw):
        self.gid, self.db, self.admin, self.api = new_game("tm")["id"], db, admin_api, player_api
        tm_headlines_over(db, self.gid, turn)
        self.game.current_turn = turn
        for st in db.query(cm.CastleGameState).filter_by(game_id=self.gid):
            st.current_turn = turn
        db.commit()
        gv = {k: v for k, v in gv.items() if k not in ("tm_window_cfg", "tm_rules", N.SEA_WARS)}
        self.put(**gv, tm_window_cfg={p: {k: "held" for k in W.GROUPS} for p in FOUR}, **kw)
        for i in db.query(cm.CastleGameCardInstance).filter_by(game_id=self.gid):
            if i.card.card_natural_id in NAMES:              # no dealt copy of a card of the test
                db.delete(i)
        db.commit()
        for p, cards in (hands or {}).items():
            for c in cards:
                card(self, c, NAMES[c][0], holder=p, card_type=NAMES[c][1])
        if who:
            self.impulse(who, cp)

    game = property(lambda self: (self.db.expire_all(), self.db.get(cm.CastleGame, self.gid))[1])
    gv = property(lambda self: self.game.game_variables or {})
    st = property(lambda self: E.state(self.gv))
    first = property(lambda self: (OQ.first(self.gv, self.game.current_turn) or {}).get("key"))

    def seat(self, f):
        return next(p for p in self.game.players if p.faction == f)

    def put(self, **gv):
        de._tm_save_gv(self.db, self.game, dict(self.gv, **gv))
        self.db.commit()

    def impulse(self, who, cp=6):
        de.tm_impulse_note(self.db, self.game, self.seat(who), "ops", None, "t", cp=cp)
        self.db.commit()

    def call(self, who, method, path, json=None, **params):
        api = self.admin if who == "moderator" else self.api(SEATS[who])
        params = dict(params, **({} if who == "moderator" else {"faction": who}))
        return api(method, f"/games/{self.gid}{path}", ok=False, params=params, **({"json": json} if json is not None else {}))

    def post(self, who, path, **json):
        return self.call(who, "POST", path, json)

    def move(self, who, frm, to, *picks):
        return self.post(who, "/tm/move", **{"from": frm, "to": to, "picks": list(picks)})

    def inst(self, nid):
        return next(i for i in self.db.query(cm.CastleGameCardInstance).filter_by(game_id=self.gid, state="in_hand")
                    if i.card.card_natural_id == nid)

    def play(self, who, nid, kind="event"):
        return self.post(who, f"/cards/{self.inst(nid).id}/play", play_type=kind)

    def units(self, sid, power):
        f = E.land_at(self.gv, sid).get(power)
        return E.n_units(f["units"]) if f else 0

    def spent(self):
        return sum(x.get("cp") or 0 for e in self.gv["tm_impulse"]["log"] for x in e.get("spent") or [])

    def log(self, kind):
        return [a.action_data for a in self.db.query(cm.CastleActionLog).filter_by(game_id=self.gid, action_type=kind)]

    def answer(self, who=None, key=None):
        """The question asked first, answered by its player in the simplest way that is legal."""
        q = OQ.first(self.gv, self.game.current_turn)
        gv, who = self.gv, who or q["who"][0]
        if q["key"] == OQ.CARD:
            return self.post(who, "/events/witchcraft-response", use=False, faction=who)
        if q["key"] == OQ.EVENT:
            fields = gv["tm_event"]["form"]["fields"]
            pick = lambda f: [o["value"] for o in f["options"]][:max(f["min"], 0)]
            return self.post(who, "/tm/event", answers={f["key"]: pick(f) for f in fields})
        if q["key"] == OQ.PLAGUE:
            p, left, out = gv["tm_plague"], gv["tm_plague"]["hits"], []
            for x in p["picks"]:
                if x.get("cls") and left:
                    out.append(dict(x, n=min(left, x["n"])))
                    left -= out[-1]["n"]
            return self.post(who, "/tm/plague", losses=out)
        if q["key"] in (OQ.SIEGE_RETREAT, OQ.PORT_RETREAT):
            siege = q["key"] == OQ.SIEGE_RETREAT
            todo = gv["tm_siege_retreats" if siege else "tm_port_retreats"][0]
            return self.post(who, "/tm/siege-retreat" if siege else "/tm/port-retreat", space=todo["space"], to=todo["destinations"][0])
        st = self.st
        ask = (st.get("pending") or {}).get("ask") or st["step"]
        dest = ((st.get("pending") or {}).get("destinations") or [None])[0]
        action, data = {"intercept": ("decline", {}), "avoid": ("decline", {}), "withdraw": ("stay", {}), "charge": ("no_charge", {}),
                        "combat": ("done", {}), "retreat": ("retreat", {"to": dest}), "break": ("break", {"to": dest})}.get(ask, ("pass", {}))
        if ask == "losses":
            from app.castle.games.tm import battle as B
            lo = (st.get("loss_queue") or [None])[0]
            opts = B.loss_options(gv, lo["space"], lo["powers"], lo["n"], lo["first_cav"], lo.get("half", True), lo.get("split", False),
                                  lo.get("all_cav", False)) if lo else \
                E.loss_choices(gv, st["pending"]["space"], st["losses"]["powers"], st["pending"]["n"],
                               [p for p in st["pending"]["avail"] if p.get("cls")])
            action, data = "losses", {"picks": opts[0]}
        return self.post(who, "/tm/engagement", action=action, data=data, q=W.question(st))

    def answer_all(self, n=60):
        """Every question answered in its order: what each one opens too."""
        for _ in range(n):
            if not self.first:
                for f in (de.tm_gate(self.gv, self.game.current_turn) or {}).get("waiting") or []:       # the moment after an action
                    assert self.post(f, "/tm/impulse-gate", action="pass").status_code == 200
                return
            r = self.answer()
            assert r.status_code == 200, (self.first, r.text)
        raise AssertionError(f"no end: {OQ.open_questions(self.gv, self.game.current_turn)}")


@pytest.fixture
def tab(new_game, admin_api, player_api, db):
    return lambda gv, **kw: T(new_game, admin_api, player_api, db, gv, **kw)


# ── the matrix: every question against every action ───────────────────────────

NW = [("nasrid", "spain"), ("france", "spain"), ("north_africa", "spain")]


def _board(tab, **kw):
    """Spain's impulse in Turn 4, with room for every kind of question and of action."""
    gv = _gv(_u("malaga", "nasrid", 3), _u("malaga", "castile", 1), _u("alhama", "castile", 3), _u("loja", "nasrid", 2),
             _u("seville", "castile", 3), _u("seville", "castile", 1, "cav"), _u("cordoba", "castile", 3), MIL("cordoba", "castile", 2),
             _status("cordoba", "plague"), _u("corunna", "portugal", 1), _ship("corunna", "spain"), _ship("alboran", "north_africa"),
             _ship("alboran", "spain"), _u("lisbon", "portugal", 6), [{"kind": "nao", "id": "nao_s01", "space": "ocean_1"}],
             ctrl={"malaga": "castile", "alhama": "castile", "sohail": "castile", "loja": "nasrid", "seville": "castile", "jerez": "castile",
                   "cordoba": "castile", "corunna": "portugal", "lisbon": "portugal"}, war=NW)
    gv = SG.record(gv, "malaga", "muslim", ["nasrid"], "spain", ["castile"], 3, 0)
    return tab(gv, hands={"muslim": ["TM-055"], "spain": ["TM-061", "TM-086"], "portugal": ["TM-062"]}, **kw)


def _ask_event(t):
    from app.castle.games.tm.events_db import EventPort
    insurgents = [{"kind": "unit", "space": "tribal_insurrection", "ctype": "tribal.reg.2-1", "v": 1, "face": "R"} for _ in range(4)]
    t.put(tm_markers=t.gv["tm_markers"] + insurgents)
    EV.fw_deploy_late(EventPort(t.db, t.game, None, "t"), "tribal_insurrection", "portugal")
    t.db.commit()


def _ask_plague(t):
    pend = {"from": "cordoba", "to": "loja", "picks": [R("castile", 2), R("castile", 2, "inf|M")], "hits": 1, "leaders_out": [],
            "player": "spain", "turn": 4}
    t.put(tm_plague=pend)


def _ask_battle(t):
    r = t.move("spain", "alhama", "loja", R("castile", 3))
    assert r.status_code == 200, r.text


def _ask_card(t):
    r = t.post("portugal", "/tm/response-config", mode="pause", targets={"TM-055": "any"})
    assert r.status_code == 200, r.text
    r = t.post("muslim", "/tm/assault", space="malaga", picks=[], card="TM-055")
    assert r.status_code == 200 and t.gv.get("pending_witchcraft"), r.text


QUESTIONS = {
    OQ.CARD: _ask_card, OQ.EVENT: _ask_event, OQ.ENGAGEMENT: _ask_battle, OQ.PLAGUE: _ask_plague,
    OQ.SIEGE_RETREAT: lambda t: t.put(tm_siege_retreats=[{"space": "malaga", "player": "muslim", "powers": ["nasrid"], "defender": "spain",
                                                          "destinations": SG.retreat_spaces(t.gv, 4, "malaga", ["nasrid"]) or ["ronda"]}]),
    OQ.PORT_RETREAT: lambda t: t.put(tm_port_retreats=[{"space": "corunna", "power": "spain", "player": "spain",
                                                        "destinations": ["cantabrian", "portuguese"]}]),
}
WHO = {OQ.CARD: "portugal", OQ.EVENT: "portugal", OQ.ENGAGEMENT: "muslim", OQ.PLAGUE: "spain", OQ.SIEGE_RETREAT: "muslim", OQ.PORT_RETREAT: "spain"}
P = lambda who, path, **json: (lambda t: t.post(who, path, **json))
ACTIONS = {
    "end the impulse": P("spain", "/tm/impulse/done"),
    "pass": P("spain", "/end-turn", once=True),
    "move": lambda t: t.move("spain", "seville", "jerez", R("castile")),
    "sail": lambda t: t.move("spain", "alboran", "tyrrhenian", R("spain", 1, "ns|S")),
    "recruit": P("spain", "/tm/actions", action="mercenary", choice="seville", power="castile"),
    "note CP": P("spain", "/tm/cp", action="regular", cp=1),
    "assault": P("spain", "/tm/assault", space="malaga", picks=[R("castile")]),
    "an immediate assault": P("muslim", "/tm/assault", space="malaga", picks=[], card="TM-055"),
    "piracy": P("spain", "/tm/piracy", zone="alboran", target="muslim"),
    "ocean piracy": P("spain", "/tm/nao-piracy", nao="nao_s01", target="portugal"),
    "found a settlement": P("spain", "/tm/found-settlement", nao="nao_s01", colony="elmina"),
    "cartography": P("spain", "/tm/cartography", zone="ocean_1", player="spain"),
    "a foreign war": P("spain", "/tm/foreign-war", box="ottoman_venetian_war"),
    "its deployment": P("portugal", "/tm/foreign-war/deploy", box="tribal_insurrection"),
    "begin a siege": P("spain", "/tm/siege-begin", space="loja"),
    "war on the Papacy": P("spain", "/tm/papacy-war"),
    "extend": P("spain", "/tm/spain-extend", kind="canary_leader", leader="isabella", to="lanzarote"),
    "Senlis": P("france", "/tm/senlis"),
    "Barcelona": P("france", "/tm/barcelona", mode="a"),
    "a card for CP": lambda t: t.play("spain", "TM-086", "ops"),
    "an event": lambda t: t.play("spain", "TM-086"),
    "a response card for CP": lambda t: t.play("spain", "TM-061", "ops"),
    "a response card": lambda t: t.play("spain", "TM-061"),
    "the end of the turn": P("france", "/advance-turn"),
}
FREE = {(OQ.ENGAGEMENT, "a response card")}            # 6.1: the cards of any moment, in a battle too


@pytest.mark.parametrize("key", QUESTIONS)
def test_matrix_nothing_goes_on_while_something_is_asked_and_its_player_can_answer(tab, monkeypatch, key):
    dice(monkeypatch)
    t = _board(tab)
    QUESTIONS[key](t)
    assert t.first == key
    was, cp = copy.deepcopy(t.gv), t.spent()
    who = {} if key == OQ.CARD else t.call("france", "GET", "/tm/waiting").json()
    if key != OQ.CARD:
        assert who["who"] in ([WHO[key]], []), who
    for name, do in ACTIONS.items():
        r = do(t)
        if (key, name) in FREE:
            continue
        # (Portugal's own insurrection is not fought before its form is there: it asks nothing twice)
        assert r.status_code in (400, 403, 409), f"{name} during {key}: {r.status_code} {r.text[:200]}"
        if name == "pass" and r.status_code == 200:
            continue
        assert t.gv == was, f"{name} during {key} changed the game"
    assert t.spent() == cp
    menu = t.call("spain", "GET", "/tm/actions")
    assert key == OQ.CARD or all(a.get("why_not") for a in menu.json()["actions"]), menu.text
    game = t.call("spain", "GET", "").json()
    assert game["tm_question"]["key"] == key and game["tm_question"]["text"]
    assert WHO[key] in [q["who"] for q in OQ.open_questions(t.gv, 4)][0]
    t.answer_all()
    assert t.call("spain", "GET", "").json()["tm_question"] is None
    r = t.move("spain", "seville", "jerez", R("castile"))
    assert r.status_code == 200, r.text


@pytest.mark.parametrize("a,b", itertools.combinations([k for k in QUESTIONS if k != OQ.CARD], 2))
def test_matrix_two_questions_never_block_each_other(tab, monkeypatch, a, b):
    dice(monkeypatch)
    t = _board(tab)
    for k in sorted((a, b), key=lambda k: k != OQ.ENGAGEMENT):              # the battle is opened by a move, before the other
        QUESTIONS[k](t)
    keys = [q["key"] for q in OQ.open_questions(t.gv, 4)]
    assert set(keys) == {a, b}
    t.answer_all()
    assert t.post("spain", "/tm/impulse/done").status_code == 200


def test_matrix_a_card_waiting_for_witchcraft_goes_before_all(tab, monkeypatch):
    dice(monkeypatch)
    t = _board(tab)
    _ask_card(t)
    for k in (OQ.EVENT, OQ.SIEGE_RETREAT, OQ.PORT_RETREAT, OQ.PLAGUE):
        QUESTIONS[k](t)
    assert [q["key"] for q in OQ.open_questions(t.gv, 4)][0] == OQ.CARD
    t.answer_all()


def test_the_order_has_no_loops():
    """before(q) is always earlier in the list, whatever is open: the first question waits for nobody."""
    for step in ("battle", "n_gather"):
        gv = _gv(_u("malaga", "nasrid"), _ship("corunna", "spain"), _u("cordoba", "castile", 2), MIL("cordoba", "castile", 2),
                 tm_engagement={"step": step, "waiting": ["spain"], "kind": "naval", "mover": "spain", "to": "alboran", "from": "cadiz"},
                 tm_event={"nid": "x", "player": "spain", "form": {"fields": []}}, pending_witchcraft={"mode": "config", "waiting": "france"},
                 pending_conditional_succession={"faction": "muslim"},
                 tm_siege_retreats=[{"space": "malaga", "player": "muslim", "powers": ["nasrid"], "destinations": ["ronda"]}],
                 tm_port_retreats=[{"space": "corunna", "player": "spain", "power": "spain", "destinations": ["cantabrian"]}],
                 tm_plague={"from": "cordoba", "to": "loja", "picks": [R("castile", 2)], "hits": 1, "player": "spain", "turn": 1})
        qs = [q["key"] for q in OQ.open_questions(gv, 1)]
        assert len(qs) == len(OQ.ORDER) and OQ.before(gv, 1, qs[0]) is None
        for i, k in enumerate(qs):
            b = OQ.before(gv, 1, k)
            assert b is None or qs.index(b["key"]) < i
        assert OQ.public(gv, 1) == {"key": OQ.CARD, "who": [], "text": OQ.CARD_TEXT}          # who is asked is not said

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
         "TM-047": ("Admiralty", "combat"), "TM-059": ("Torrential Rains", "response"),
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
        return [a.action_data for a in self.db.query(cm.CastleActionLog).filter_by(game_id=self.gid, action_type=kind).order_by(cm.CastleActionLog.id)]

    def answer(self, who=None, key=None):
        """The question asked first, answered by its player in the simplest way that is legal."""
        q = OQ.first(self.gv, self.game.current_turn)
        gv, who = self.gv, who or q["who"][0]
        if q["key"] == OQ.CARD:
            return self.post(who, "/events/witchcraft-response", use=False, faction=who)
        if q["key"] == OQ.SUCCESSION:
            return self.post(who, "/tm/conditional-succession", decision="no")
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
                        "combat": ("done", {}), "retreat": ("retreat", {"to": dest}), "n_retreat": ("retreat", {"to": dest}), "break": ("break", {"to": dest})}.get(ask, ("pass", {}))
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
    return tab(gv, forced_events_applied_turn=4, hands={"muslim": ["TM-055"], "spain": ["TM-061", "TM-086"], "portugal": ["TM-062"]}, **kw)


def _end_turn(t):
    was = {p.id: p.passed_current_turn for p in t.game.players}
    for p in t.game.players:
        p.passed_current_turn = True
    t.db.commit()
    r = t.post("france", "/advance-turn")
    for p in t.game.players:
        p.passed_current_turn = was[p.id]
    t.db.commit()
    return r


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
    OQ.CARD: _ask_card, OQ.EVENT: _ask_event,
    OQ.SUCCESSION: lambda t: t.put(pending_conditional_succession={"faction": "muslim", "new_ruler": "Boabdil", "card_natural_id": "TM-025"}),
    OQ.ENGAGEMENT: _ask_battle, OQ.PLAGUE: _ask_plague,
    OQ.SIEGE_RETREAT: lambda t: t.put(tm_siege_retreats=[{"space": "malaga", "player": "muslim", "powers": ["nasrid"], "defender": "spain",
                                                          "destinations": SG.retreat_spaces(t.gv, 4, "malaga", ["nasrid"]) or ["loja"]}]),
    OQ.PORT_RETREAT: lambda t: t.put(tm_port_retreats=[{"space": "corunna", "power": "spain", "player": "spain",
                                                        "destinations": ["cantabrian", "portuguese"]}]),
}
WHO = {OQ.CARD: "portugal", OQ.SUCCESSION: "muslim", OQ.EVENT: "portugal", OQ.ENGAGEMENT: "muslim", OQ.PLAGUE: "spain", OQ.SIEGE_RETREAT: "muslim", OQ.PORT_RETREAT: "spain"}


def _ask_nao_voyage(t):
    """Torrential Rains before a Nao's navigation roll (16.1 step 3)."""
    card(t, "TM-059", NAMES["TM-059"][0], holder="portugal", card_type="response")
    r = t.move("spain", "ocean_1", "ocean_2", {"item": {"kind": "nao", "id": "nao_s01"}})
    assert r.status_code == 200 and t.st["kind"] == "nao_voyage", r.text


def _ask_ov_war(t):
    """Admiralty after the dice of a round of the Ottoman-Venetian War (20.9)."""
    from app.castle.games.tm import ov_war as OV
    from app.castle.games.tm.events_db import EventPort
    card(t, "TM-047", NAMES["TM-047"][0], holder="portugal", card_type="combat")
    OV.setup(EventPort(t.db, t.game, None, "t"), "spain")
    t.db.commit()
    r = t.post("spain", "/tm/foreign-war", box=OV.BOX)
    for _ in range(6):                                       # before the dice: the cards and the Great Captain
        if not t.gv.get("tm_event"):
            break
        f = t.gv["tm_event"]["form"]["fields"]
        assert t.post(t.gv["tm_event"]["asks"], "/tm/event", answers={x["key"]: ["no"] for x in f}).status_code == 200
    assert r.status_code == 200 and t.st and t.st["kind"] == "ov_war", (r.text, t.gv.get("tm_event"))


SEQUENCES = {"nao_voyage": _ask_nao_voyage, "ov_war": _ask_ov_war}      # the other ways the ENGAGEMENT question is asked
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
    "the end of the turn": _end_turn,
}
FREE = {(OQ.ENGAGEMENT, "a response card")}            # 6.1: the cards of any moment, in a battle too


@pytest.mark.parametrize("key", [*QUESTIONS, *SEQUENCES])
def test_matrix_nothing_goes_on_while_something_is_asked_and_its_player_can_answer(tab, monkeypatch, key):
    dice(monkeypatch)
    for done in ("tm_replacements_pending", "tm_resources_pending", "tm_nasrid_choice_pending"):     # the Winter's own steps
        monkeypatch.setattr(de, done, lambda *_a: [])
    t = _board(tab)
    ask, asked = {**QUESTIONS, **SEQUENCES}[key], "portugal" if key in SEQUENCES else WHO[key]
    ask(t)
    key = OQ.ENGAGEMENT if key in SEQUENCES else key
    assert t.first == key
    was, cp = copy.deepcopy(t.gv), t.spent()
    who = {} if key == OQ.CARD else t.call("france", "GET", "/tm/waiting").json()
    if key != OQ.CARD:
        assert who["who"] in ([asked], []), who
    text = OQ.problem(t.gv, 4)
    for name, do in ACTIONS.items():
        r = do(t)
        assert r.status_code in (400, 403, 409), f"{name} during {key}: {r.status_code} {r.text[:200]}"
        if (key, name) not in FREE:                         # refused because of the question, not for another reason
            assert r.json()["detail"] in (text, "A battle, assault or piracy is still to be resolved"), f"{name} during {key}: {r.text[:200]}"
        assert t.gv == was, f"{name} during {key} changed the game"
    assert t.spent() == cp
    menu = t.call("spain", "GET", "/tm/actions")
    assert key == OQ.CARD or all(a.get("why_not") for a in menu.json()["actions"]), menu.text
    game = t.call("spain", "GET", "").json()
    assert game["tm_question"]["key"] == key and game["tm_question"]["text"]
    assert asked in [q["who"] for q in OQ.open_questions(t.gv, 4)][0]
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
    for k in (OQ.SUCCESSION, OQ.EVENT, OQ.SIEGE_RETREAT, OQ.PORT_RETREAT, OQ.PLAGUE):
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
                 tm_siege_retreats=[{"space": "malaga", "player": "muslim", "powers": ["nasrid"], "destinations": ["loja"]}],
                 tm_port_retreats=[{"space": "corunna", "player": "spain", "power": "spain", "destinations": ["cantabrian"]}],
                 tm_plague={"from": "cordoba", "to": "loja", "picks": [R("castile", 2)], "hits": 1, "player": "spain", "turn": 1})
        qs = [q["key"] for q in OQ.open_questions(gv, 1)]
        assert len(qs) == len(OQ.ORDER) and OQ.before(gv, 1, qs[0]) is None
        for i, k in enumerate(qs):
            b = OQ.before(gv, 1, k)
            assert b is None or qs.index(b["key"]) < i
        assert OQ.public(gv, 1) == {"key": OQ.CARD, "who": [], "text": OQ.CARD_TEXT}          # who is asked is not said


# ── FIXEV-1: an event's form, and the units it names ─────────────────────────

def test_fixev1_a_form_with_old_options_is_made_again(tab, monkeypatch):
    dice(monkeypatch)
    t = _board(tab)
    _ask_event(t)
    form = t.gv["tm_event"]["form"]
    old = [o["value"] for o in form["fields"][0]["options"]]
    assert old
    # a game saved with the bug, where the units named had left before the answer
    gone = {v.split("|")[0] for v in map(str, old)}
    t.put(tm_markers=[m for m in t.gv["tm_markers"] if not (m.get("kind") == "unit" and m.get("space") == "lisbon")])
    for _ in range(3):
        if not t.gv.get("tm_event"):
            break
        r = t.answer()
        if r.status_code != 200:
            continue
    assert not t.gv.get("tm_event"), (r.text, gone)


# ── FIXLAND-1: the losses to the Plague and a sequence ───────────────────────

def test_fixland1_no_sequence_opens_over_the_losses_to_the_plague(tab, monkeypatch):
    t = _board(tab)
    dice(monkeypatch, 1, 6, 6, 6)
    r = t.move("spain", "cordoba", "loja", R("castile", 2), R("castile", 2, "inf|M"))
    assert r.status_code == 200 and t.gv.get("tm_plague"), r.text
    r = t.post("muslim", "/tm/assault", space="malaga", picks=[], card="TM-055")
    assert r.status_code == 409 and "Plague space" in r.text and not t.st
    r = t.answer()
    assert r.status_code == 200 and not t.gv.get("tm_plague") and t.units("cordoba", "castile") == 1, r.text
    t.answer_all()


def test_fixland1_a_game_saved_with_both_open_goes_on(tab, monkeypatch):
    dice(monkeypatch)
    t = _board(tab)
    _ask_battle(t)
    _ask_plague(t)
    assert [q["key"] for q in OQ.open_questions(t.gv, 4)] == [OQ.ENGAGEMENT, OQ.PLAGUE]
    r = t.post("spain", "/tm/plague", losses=[R("castile", 1, "inf|M")])
    assert r.status_code == 409 and "is still being resolved" in r.text
    t.answer_all()
    assert not t.st and not t.gv.get("tm_plague")


# ── FIXLAND-2: the retreat of a broken siege (15.3) ──────────────────────────

def _broken(tab, to=("alhama", "sohail"), **kw):
    gv = _gv(_u("malaga", "nasrid", 1), _u("malaga", "castile", 2), _u("loja", "nasrid", 3), _u("seville", "castile", 2),
             ctrl={"malaga": "nasrid", "alhama": "castile", "sohail": "castile", "loja": "nasrid", "seville": "castile"}, war=[("nasrid", "spain")])
    t = tab(gv, who="muslim", **kw)
    t.put(tm_siege_retreats=[{"space": "malaga", "player": "spain", "powers": ["castile"], "defender": "muslim", "destinations": list(to)}])
    return t


def test_fixland2_the_stack_retreats_before_anything_else(tab, monkeypatch):
    dice(monkeypatch)
    t = _broken(tab)
    r = t.move("muslim", "loja", "alhama", R("nasrid", 3))
    assert r.status_code == 409 and "retreats (15.3)" in r.text
    assert t.call("spain", "GET", "/tm/waiting").json()["who"] == ["spain"]
    r = t.post("spain", "/tm/siege-retreat", space="malaga", to="alhama")
    assert r.status_code == 200 and t.units("alhama", "castile") == 2, r.text
    assert not t.gv.get("tm_siege_retreats")
    assert t.move("muslim", "loja", "alhama", R("nasrid", 3)).status_code == 200


def test_fixland2_its_places_are_looked_at_again(tab, monkeypatch):
    """A game saved with the bug: one of the two places has been taken by the enemy since."""
    dice(monkeypatch)
    t = _broken(tab)
    t.put(tm_markers=t.gv["tm_markers"] + _u("alhama", "nasrid", 3))
    r = t.post("spain", "/tm/siege-retreat", space="malaga", to="alhama")
    assert r.status_code == 400 and t.units("malaga", "castile") == 2, r.text
    r = t.post("spain", "/tm/siege-retreat", space="malaga", to="sohail")
    assert r.status_code == 200 and t.units("sohail", "castile") == 2, r.text


def test_fixland2_a_stack_that_has_left_is_not_asked(tab, monkeypatch):
    dice(monkeypatch)
    t = _broken(tab)
    t.put(tm_markers=[m for m in t.gv["tm_markers"] if not (m.get("space") == "malaga" and str(m.get("ctype", "")).startswith("castile"))])
    assert t.first is None
    assert t.move("muslim", "loja", "alhama", R("nasrid", 3)).status_code == 200
    assert not t.gv.get("tm_siege_retreats")


# ── FIXCP-1: France signs in its own impulse ─────────────────────────────────

@pytest.mark.parametrize("path,json", (("/tm/barcelona", {"mode": "a"}), ("/tm/senlis", {})))
def test_fixcp1_france_signs_in_its_own_impulse_only(tab, monkeypatch, path, json):
    dice(monkeypatch)
    t = _board(tab)
    t.put(tm_impulse=dict(t.gv["tm_impulse"], current="france"))         # so it is from the moment Spain plays its card
    r = t.post("france", path, **json)
    assert r.status_code == 400 and "extending its own impulse" in r.text
    t.impulse("france")
    n = IMP.to_give_up(t.gv["tm_impulse"], t.game.current_turn or 1, "france")
    if n:                                                                # the card's CP first (the owner, 27 Dec 2026)
        assert "Spend the CP" in t.post("france", path, **json).text
        assert t.post("france", "/tm/impulse/give-up", cp=n).status_code == 200
    r = t.post("france", path, **json)
    assert r.status_code == 200, r.text


# ── FLOW-A1: a card that cannot be played asks nobody ────────────────────────

def test_flowa1_a_card_that_cannot_be_played_is_not_held(tab, monkeypatch):
    dice(monkeypatch)
    t = _board(tab, who=None)
    card(t, "TM-097", "War Preparations", holder="muslim", card_type="event")
    assert t.post("portugal", "/tm/response-config", mode="pause", targets={"TM-097": "any"}).status_code == 200
    r = t.play("muslim", "TM-097")
    assert r.status_code == 400 and "War Segment" in r.text and not t.gv.get("pending_witchcraft")


def test_flowa1_a_card_held_that_can_no_longer_be_played_lets_the_table_go_on(tab, monkeypatch):
    """A game saved with the bug."""
    dice(monkeypatch)
    t = _board(tab)
    card(t, "TM-097", "War Preparations", holder="spain", card_type="event")
    t.put(pending_witchcraft={"mode": "config", "waiting": "portugal", "player_faction": "spain", "card_name": "War Preparations",
                              "deferred": {"kind": "replay_play", "instance_id": t.inst("TM-097").id, "player_id": t.seat("spain").id,
                                           "play_type": "event"}})
    r = t.post("portugal", "/events/witchcraft-response", use=False, faction="portugal")
    assert r.status_code == 200 and not t.gv.get("pending_witchcraft") and t.inst("TM-097"), r.text
    assert "War Segment" in t.log("tm_held_card_void")[0]["why"]
    assert t.move("spain", "seville", "jerez", R("castile")).status_code == 200


# ── FLOW-A2, FIXLAND-11: a dismount while something is asked about that stack ─

def test_flowa2_the_losses_to_the_plague_after_a_dismount(tab, monkeypatch):
    gv = _gv(_u("cordoba", "castile", 3), _u("cordoba", "castile", 2, "cav"), _status("cordoba", "plague"), ctrl={"cordoba": "castile", "seville": "castile"})
    t = tab(gv)
    dice(monkeypatch, 1, 1, 6, 6)
    r = t.move("spain", "cordoba", "seville", R("castile", 2), CAV("castile", 2))
    assert r.status_code == 200 and t.gv["tm_plague"]["hits"] == 2, r.text
    before = t.units("seville", "castile") + t.units("cordoba", "castile")
    assert t.post("spain", "/tm/dismount", space="cordoba", power="castile", n=2).status_code == 200
    assert t.post("spain", "/tm/plague", losses=[CAV("castile", 2)]).status_code == 400
    r = t.post("spain", "/tm/plague", losses=[R("castile", 2)])
    assert r.status_code == 200 and t.units("seville", "castile") + t.units("cordoba", "castile") == before - 2, r.text


def test_fixland11_avoiding_battle_after_a_dismount(tab, monkeypatch):
    dice(monkeypatch)
    gv = _gv(_u("loja", "nasrid", 1), _u("loja", "nasrid", 2, "cav"), _u("alhama", "castile", 4), _u("malaga", "nasrid", 1),
             ctrl={"loja": "nasrid", "alhama": "castile", "malaga": "nasrid", "granada": "nasrid"}, war=[("nasrid", "spain")])
    t = tab(gv)
    assert t.move("spain", "alhama", "loja", R("castile", 4)).status_code == 200
    while t.st["pending"]["ask"] != "avoid":
        assert t.answer().status_code == 200
    assert t.post("muslim", "/tm/dismount", space="loja", power="nasrid", n=2).status_code == 200
    assert [(p["cls"], p["n"]) for p in t.st["pending"]["avail"] if p.get("cls")] == [("nasrid|inf|R", 3)]
    to = t.st["pending"]["destinations"][0]
    r = t.post("muslim", "/tm/engagement", action="avoid", data={"to": to, "picks": [R("nasrid", 3)]}, q=W.question(t.st))
    assert r.status_code == 200, r.text


# ── FIXLAND-6: no impulse ends over the losses to the Plague ─────────────────

def test_fixland6_the_impulse_waits_for_the_losses_to_the_plague(tab, monkeypatch):
    t = _board(tab, cp=1)
    dice(monkeypatch, 1, 6, 6, 6)
    assert t.move("spain", "cordoba", "loja", R("castile", 2), R("castile", 2, "inf|M")).status_code == 200
    r = t.post("spain", "/tm/impulse/done")
    assert r.status_code == 400 and r.json()["detail"] == OQ.PLAGUE_TEXT
    t.answer_all()
    assert t.spent() == 1 and t.post("spain", "/tm/impulse/done").status_code == 200


# ── FLOW-1, FLOW-2, CARDS-A1: requests made by hand ──────────────────────────

def test_flow1_a_player_does_not_say_how_many_cp_an_event_gave(tab, monkeypatch):
    dice(monkeypatch)
    t = _board(tab)
    was = t.gv["tm_impulse"]
    assert t.post("spain", "/tm/event-cp", cp=10).status_code == 403 and t.gv["tm_impulse"] == was


def test_cardsa1_an_assault_and_a_foreign_war_need_an_impulse(tab, monkeypatch):
    dice(monkeypatch)
    t = _board(tab, who=None)
    t.put(tm_winter_started_turn=4)
    was = t.gv
    for who, path, json in (("muslim", "/tm/assault", {"space": "malaga", "picks": [R("nasrid")]}), ("france", "/tm/foreign-war", {"box": "war_burgundy"}),
                            ("muslim", "/tm/foreign-war", {"box": "ottoman_venetian_war"})):
        r = t.post(who, path, **json)
        assert r.status_code == 400 and "Action Phase" in r.text, r.text
        assert t.gv == was


# ── FLOW-A3: a card held for Witchcraft holds the board, and is not lost ─────

def test_flowa3_the_assault_held_is_made_when_nobody_cancels_it(tab, monkeypatch):
    dice(monkeypatch)
    t = _board(tab)
    _ask_card(t)
    r = t.move("spain", "alhama", "malaga", R("castile", 3))
    assert r.status_code == 409 and r.json()["detail"] == OQ.CARD_TEXT and not t.st
    assert t.answer("portugal").status_code == 200
    assert t.st["kind"] == "assault" and not t.log("tm_held_card_void")


# ── FLOW-A4: the ships of a port that has changed hands (12.2) ───────────────

def test_flowa4_the_impulse_waits_for_the_ships_of_a_lost_port(tab, monkeypatch):
    dice(monkeypatch)
    t = _board(tab, who="portugal")
    QUESTIONS[OQ.PORT_RETREAT](t)
    r = t.post("portugal", "/tm/impulse/done")
    assert r.status_code == 400 and "retreat (12.2)" in r.text
    assert t.post("spain", "/tm/port-retreat", space="corunna", to="cantabrian").status_code == 200
    assert t.post("portugal", "/tm/impulse/done").status_code == 200


# ── ORAACT-A1: the extension to the Canary Islands (16.3, 13.1) ──────────────

def test_oraacta1_the_canary_extension_looks_at_the_plague_and_the_enemy():
    gv = _gv(_lead("valladolid", "isabella"), ctrl={"valladolid": "castile", "lanzarote": "castile"})
    to = lambda gv: next((m["to"] for m in X.canary_moves(gv, 3) if m["leader"] == "isabella"), [])
    assert "lanzarote" in to(gv)
    assert "lanzarote" not in to(dict(gv, tm_markers=gv["tm_markers"] + _status("lanzarote", "plague")))
    foe = _gv(_lead("valladolid", "isabella"), _u("lanzarote", "portugal", 4), ctrl={"valladolid": "castile", "lanzarote": "castile"},
              war=[("portugal", "spain")])
    assert "lanzarote" not in to(foe)
    ill = dict(gv, tm_markers=gv["tm_markers"] + _status("valladolid", "plague"))
    at = lambda gv: next(m["space"] for m in gv["tm_markers"] if m.get("kind") == "leader" and m.get("id") == "isabella")
    assert at(X.move_leader(ill, 3, "isabella", "lanzarote", lambda why: 2)) == PL.TURN_TRACK
    assert at(X.move_leader(ill, 3, "isabella", "lanzarote", lambda why: 3)) == "lanzarote"


# ── FIXSEA-2, FIXSEA-4: the Winter goes on in its order (18) ─────────────────

def _winter(t, **st):
    t.put(tm_winter_started_turn=4, forced_events_applied_turn=4, tm_resources=dict({"turn": 4, "done": {}, "pending": {}, "started": True}, **st))


@pytest.mark.parametrize("opened", (False, True))
def test_fixsea2_the_winter_waits_for_the_naval_battle_of_an_outbreak(tab, monkeypatch, opened):
    dice(monkeypatch)
    gv = _gv(_ship("alboran", "spain"), _ship("alboran", "nasrid"), _u("seville", "castile", 2), ctrl={"seville": "castile"},
             war=[("nasrid", "spain")])
    gv["tm_markers"] = [m for m in gv["tm_markers"] if not (str(m.get("ctype", "")).endswith(".ns") and m.get("space") != "alboran")]
    t = tab(gv, who=None)
    _winter(t)
    t.put(**{N.SEA_WARS: [["nasrid", "spain"]]})
    if opened:
        from app.castle.games.tm.engagement_db import DbPort
        N.outbreak_due(DbPort(t.db, t.game, None, "t"))
        t.db.commit()
        assert t.st["outbreak"]
    r = t.post("spain", "/tm/resources/roll", key="fleet:spain", opts={"plan": {}})
    assert r.status_code == 400 and ("naval battle" in r.text or "still being resolved" in r.text), r.text
    assert sum(m.get("ctype") == "spain.ns" and m["space"] == "alboran" for m in t.gv["tm_markers"]) == 1
    if opened:
        assert "still being resolved" in t.move("spain", "seville", "jerez", R("castile")).text
        t.answer_all()
        r = t.post("spain", "/tm/resources/roll", key="fleet:spain", opts={"plan": {}})
        assert "naval battle" not in r.text and "still being resolved" not in r.text, r.text


def test_sim1_and_fixsea2_the_war_of_a_card_forced_in_the_winter_is_fought_before_its_dice(tab, monkeypatch):
    """18.1 before 18.5: Cardinal Cisneros Regent begins the war as when it is played, and 9.4's battle holds the Winter."""
    dice(monkeypatch)
    gv = _gv(_ship("alboran", "spain"), _ship("alboran", "north_africa"), _u("seville", "castile", 2), ctrl={"seville": "castile"})
    t = tab(gv, turn=6, who=None, rulers={"spain": "ferdinand_ii"})
    card(t, "TM-037", "Cardinal Cisneros Regent")
    _winter(t, turn=6)
    t.put(tm_winter_started_turn=6)
    de._tm_process_forced_cards(t.db, t.game, 6, None, "t")
    t.db.commit()
    assert t.gv["cisneros_regent"] and de._tm_winter_event_open(t.gv) and ((t.st or {}).get("outbreak") or t.gv.get(N.SEA_WARS))
    r = t.post("spain", "/tm/resources/roll", key="fleet:spain", opts={"plan": {}})
    assert r.status_code == 400 and ("naval battle" in r.text or "still being resolved" in r.text), r.text
    from app.castle.games.tm.engagement_db import DbPort
    if not t.st:
        N.outbreak_due(DbPort(t.db, t.game, None, "t"))                  # as after every write (derived.py)
        t.db.commit()
    assert t.st["outbreak"] and t.first == OQ.ENGAGEMENT
    t.answer_all()
    assert not de._tm_winter_event_open(t.gv)


def test_fixsea4_the_algiers_step_waits_for_the_losses_to_the_plague(tab, monkeypatch):
    dice(monkeypatch)
    gv = _gv(_ship("algiers", "north_africa"), [dict(x, face="C") for x in _ship("algiers", "north_africa") * 2], _status("algiers", "plague"),
             ctrl={"algiers": "north_africa"}, algiers_regency=True)
    gv["tm_markers"] = [m for m in gv["tm_markers"] if not (str(m.get("ctype", "")).endswith(".ns") and m.get("space") != "algiers")]
    t = tab(gv, who=None)
    _winter(t, algiers=True, await_events=True)
    n = {c: sum(m.get("space") == "algiers" and m.get("ctype") == "north_africa.ns" and m.get("face") == c for m in t.gv["tm_markers"]) for c in "SC"}
    dice(monkeypatch, 1, *[6] * (sum(n.values()) - 1))
    r = t.move("muslim", "algiers", "barbary", *[R("north_africa", k, f"ns|{c}") for c, k in n.items()])
    assert r.status_code == 200 and t.gv.get("tm_plague"), r.text
    r = t.post("muslim", "/tm/resources/roll", key="algiers:muslim")
    assert r.status_code == 400 and r.json()["detail"] == OQ.PLAGUE_TEXT
    assert t.call("spain", "GET", "/tm/waiting").json()["who"] == ["muslim"]
    assert t.answer().status_code == 200
    r = t.post("muslim", "/tm/resources/roll", key="algiers:muslim")
    assert r.status_code == 200, r.text


def test_fixsea4_losses_left_from_an_earlier_turn_hold_nobody(tab, monkeypatch):
    """A game saved with the bug."""
    dice(monkeypatch)
    t = _board(tab)
    _ask_plague(t)
    t.put(tm_plague=dict(t.gv["tm_plague"], turn=3))
    assert t.first is None
    r = t.move("spain", "seville", "jerez", R("castile"))
    assert r.status_code == 200 and not t.gv.get("tm_plague"), r.text


# ── FIXSEA-3, RUL78-1: a damaged Nao's question belongs to its turn (18.7) ───

def _cargo(tab, turn=4):
    t = tab(_gv(), turn=turn, who="portugal")
    ids = [card(t, f"TM-9{i}", f"{i} CP", holder="portugal", card_type="resource", deck_type="naval", ops_value=i) for i in (1, 2)]
    gv = copy.deepcopy(t.gv)
    EV.ask_cargo(gv, [{"player": "portugal", "nao": "A Nao", "ids": ids}])
    t.put(**gv)
    from app.castle.games.tm.events_db import EventPort
    EV.pump(EventPort(t.db, t.game, None, "t"))
    t.db.commit()
    assert t.gv["tm_event"]["nid"] == EV.CARGO_NID
    return t, ids


@pytest.mark.parametrize("turn", (4, 7))
def test_rul78_1_and_fixsea3_the_turn_waits_for_the_damaged_naos_answer(tab, monkeypatch, turn):
    dice(monkeypatch)
    for done in ("tm_replacements_pending", "tm_resources_pending", "tm_nasrid_choice_pending"):
        monkeypatch.setattr(de, done, lambda *_a: [])
    t, ids = _cargo(tab, turn)
    t.put(forced_events_applied_turn=turn)
    r = _end_turn(t)
    assert r.status_code == 400 and "still to be resolved" in r.text
    assert t.game.current_turn == turn and t.game.status == "active"
    r = t.post("portugal", f"/cards/{ids[0]}/play", play_type="ops")                # nor is one of the two used before it
    assert r.status_code == 400, r.text
    r = t.post("portugal", "/tm/event", answers={"keep": [str(ids[1])]})
    assert r.status_code == 200 and not t.first, r.text
    held = [i.id for i in t.db.query(cm.CastleGameCardInstance).filter(cm.CastleGameCardInstance.id.in_(ids)) if i.state == "in_hand"]
    assert len(held) == 1


def test_rul78_1_a_game_where_one_of_the_two_was_used_goes_on(tab, monkeypatch):
    """A game saved with the bug: the one used is the one delivered."""
    dice(monkeypatch)
    t, ids = _cargo(tab)
    t.db.get(cm.CastleGameCardInstance, ids[0]).state = "discarded"
    t.db.commit()
    r = t.post("portugal", "/tm/event", answers={"keep": [str(ids[1])]})
    assert r.status_code == 200 and not t.first, r.text
    t.db.expire_all()
    assert t.db.get(cm.CastleGameCardInstance, ids[1]).state != "in_hand"


# ── FLOW-A8: Holy War's trade after the combat, when it is asked ─────────────

def test_flowa8_the_trade_declined_is_not_offered_again_in_the_retreat(tab, monkeypatch):
    gv = _gv(_u("cordoba", "castile", 2), _lead("cordoba", "gran_capitan"), _u("loja", "nasrid", 4), ctrl={"cordoba": "castile", "loja": "nasrid"},
             war=[("nasrid", "spain"), ("muslim", "spain")])
    t = tab(gv, who="muslim")
    imp = copy.deepcopy(t.gv["tm_impulse"])
    imp["log"][-1]["grants"] = {"holy_war": True}
    t.put(tm_impulse=imp)
    dice(monkeypatch, 6, 1, 1, 1, 1, 1, 1, then=1)
    assert t.move("muslim", "loja", "cordoba", R("nasrid", 4)).status_code == 200
    asked = False
    for _ in range(30):
        st = t.st
        assert st, "the battle ended without a retreat"
        if (st.get("pending") or {}).get("ask") == "retreat":
            break
        asked = asked or st["step"] == "b_trade" and st["pending"]["when"] == "after"
        assert t.answer().status_code == 200
    assert asked, "the trade was offered after the combat"
    assert t.call("muslim", "GET", "/tm/holy-war").json()["offer"] is None
    was = t.units("cordoba", "castile")
    r = t.post("muslim", "/tm/holy-war", own="nasrid|inf|R", theirs="castile|inf|R")
    assert r.status_code == 400 and t.units("cordoba", "castile") == was
    t.answer_all()


# ── CONC-1, CONC-2, CONC-3: a read that writes looks again once it has the lock ─

def _meanwhile(monkeypatch, gid, what):
    """Another command is saved between what a page read and the lock it takes to write."""
    from app.castle import commands
    from app.database import SessionLocal
    lock, done = commands.lock_game, []

    def late(session, game_id):
        if game_id == gid and not done:
            done.append(1)
            other = SessionLocal()
            try:
                what(other, other.get(cm.CastleGame, gid))
                other.commit()
            finally:
                other.close()
        return lock(session, game_id)
    monkeypatch.setattr(commands, "lock_game", late)
    return done


def _negotiations_over(t, turn=4):
    t.db.query(cm.CastleDiplomacyPhase).filter_by(game_id=t.gid).delete()
    t.db.query(cm.CastleHeadlinesPhase).filter_by(game_id=t.gid).delete()
    t.db.add(cm.CastleDiplomacyPhase(game_id=t.gid, turn_number=turn, status="completed"))
    g = t.game
    g.game_variables = {k: v for k, v in g.game_variables.items() if k not in ("tm_dipl", "tm_impulse")}
    t.db.commit()


def test_conc1_and_3_a_late_page_neither_undoes_a_move_nor_opens_the_segments_twice(tab, monkeypatch):
    from app.castle.games.tm import diplomacy as DIP
    from app.castle.games.tm.diplomacy_db import DbPort
    t = tab(_gv(war=[("nasrid", "spain")]), who=None)
    _negotiations_over(t)

    def other(db, game):
        assert DIP.state(DbPort(db, game), None, "t")
        de._tm_save_gv(db, game, dict(game.game_variables, tm_plans_probe="Spain declares no war"))
    done = _meanwhile(monkeypatch, t.gid, other)
    r = t.call("portugal", "GET", "/tm/diplomacy")
    assert r.status_code == 200 and done, r.text
    assert t.gv.get("tm_plans_probe") == "Spain declares no war"
    assert len(t.log("tm_dipl_started")) == 1 and len(t.log("tm_dipl_war_started")) <= 1


def test_conc2_the_headlines_opened_by_two_pages_at_once(tab, monkeypatch):
    t = tab(_gv(), who=None)
    _negotiations_over(t)
    from app.castle.games.tm import diplomacy as DIP
    t.put(**{"tm_dipl": {"turn": 4, "stage": "done"}})

    def other(db, game):
        db.add(cm.CastleHeadlinesPhase(game_id=t.gid, turn_number=4, status="pending", current_rank=0, extra_state={}))
    done = _meanwhile(monkeypatch, t.gid, other)
    r = t.call("portugal", "GET", "/tm/headlines")
    assert r.status_code == 200 and done, r.text
    assert t.db.query(cm.CastleHeadlinesPhase).filter_by(game_id=t.gid, turn_number=4).count() == 1


# ── FLOW-A2: the same in the Spring Deployment (10, 13.1) ────────────────────

def _spring(tab, monkeypatch):
    gv = _gv(ctrl={"lisbon": "portugal", "coimbra": "portugal"})
    gv["tm_markers"] = [m for m in gv["tm_markers"] if not (m.get("space") in ("lisbon", "coimbra") and m.get("kind") in ("unit", "leader"))] \
        + _u("lisbon", "portugal", 2) + _u("lisbon", "portugal", 2, "cav") + _status("lisbon", "plague")
    t = tab(gv, who=None, tm_spring={"turn": 4, "stage": "troops", "idx": 1, "done": {}, "order": list(FOUR)})
    dice(monkeypatch, 1, 5, 2, 6)
    plans = [{"power": "portugal", "origin": "lisbon", "dest": "coimbra", "units": {"portugal|inf|R": 2, "portugal|cav|": 2}, "leaders": []}]
    from app.castle.games.tm import spring as SP
    plans += [{"power": p, "skip": True} for p in SP.deploy_powers(t.game, "portugal") if p != "portugal"]
    r = t.post("portugal", "/tm/spring/deploy", plans=plans)
    assert r.status_code == 200 and t.gv["tm_spring"]["plague"]["rolls"]["portugal"]["hits"] == 2, r.text
    return t


def test_flowa2_the_spring_goes_on_after_a_dismount(tab, monkeypatch):
    t = _spring(tab, monkeypatch)
    assert t.post("portugal", "/tm/dismount", space="lisbon", power="portugal", n=2).status_code == 200
    r = t.post("portugal", "/tm/spring/deploy", losses={"portugal": [R("portugal", 2)]})
    assert r.status_code == 200, r.text
    assert not t.gv["tm_spring"].get("plague") and t.units("coimbra", "portugal") == 2 and t.units("lisbon", "portugal") == 0


def test_flowa2_a_deployment_that_is_no_longer_possible_leaves_an_answer(tab, monkeypatch):
    """The map corrected meanwhile: the losses are taken, and the others stay where they are."""
    t = _spring(tab, monkeypatch)
    t.put(tm_markers=t.gv["tm_markers"] + _status("coimbra", "plague"))
    r = t.post("portugal", "/tm/spring/deploy", losses={"portugal": [R("portugal", 2)]})
    assert r.status_code == 200, r.text
    assert not t.gv["tm_spring"].get("plague") and t.units("coimbra", "portugal") == 0 and t.units("lisbon", "portugal") == 2

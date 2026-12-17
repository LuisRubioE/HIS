"""TM-074 Espionage before the Headlines, the rules alone, through a port kept
in memory (castle/games/tm/espionage.py)."""
import pytest

from app.castle.games.tm import espionage as R


class FakePort:
    game_type_code = "tm"
    status = "active"

    def __init__(self, turn=1, hands=None, esp_holder="muslim", dipl_done=True, headlines=False):
        self.current_turn = turn
        self._gv = {}
        self.hands = hands or {}
        self.esp_id = 74
        if esp_holder:
            self.hands.setdefault(esp_holder, []).append(card(74, "Espionage"))
        self.dipl_done = dipl_done
        self.headlines = headlines
        self.effects = []

    @property
    def game_variables(self):
        return self._gv

    def save_gv(self, gv):
        self._gv = gv
        self.effects.append(("save",))

    def log(self, uid, uname, action_type, data):
        self.effects.append(("log", action_type, data))

    def has_player(self, f):
        return f in R.ORDER

    def espionage_card(self):
        return self.esp_id

    def espionage_holder(self):
        return next((f for f, h in self.hands.items() if any(c["id"] == self.esp_id for c in h)), None)

    def holds(self, cid, f):
        return any(c["id"] == cid for c in self.hands.get(f, []))

    def hand(self, f):
        return list(self.hands.get(f, []))

    def _take(self, cid):
        for h in self.hands.values():
            for c in list(h):
                if c["id"] == cid:
                    h.remove(c)
                    return c

    def exchange(self, taken, taker, given, receiver):
        self.hands.setdefault(taker, []).append(self._take(taken))
        self.hands.setdefault(receiver, []).append(self._take(given))
        self.effects.append(("exchange", taken, given))

    def discard(self, cid):
        self._take(cid)
        self.effects.append(("discard", cid))

    def headlines_open(self):
        return self.headlines

    def diplomacy_done(self):
        return self.dipl_done

    def logs(self):
        return [e[1] for e in self.effects if e[0] == "log"]


def card(cid, name="c", home=False, deck="main"):
    return {"id": cid, "name": name, "nid": f"TM-{cid}", "cp": 2, "deck_type": deck, "home": home}


def all_ready(p, esp=None):
    for f in R.ORDER:
        R.t1_ready(p, f, esp if f == p.espionage_holder() else None)


def test_turn_1_the_holder_answers_with_ready_and_a_yes_runs_when_all_are_ready():
    p = FakePort(hands={"france": [card(1, "Fleet"), card(2, "Home", home=True)]})
    assert R.view(p, "muslim")["t1"]["espionage"]["opponents"] == ["portugal", "spain", "france"]
    assert "espionage" not in R.view(p, "france")["t1"]           # nobody else is told
    R.t1_ready(p, "muslim", {"use": True, "target": "france"})
    assert "tm_espionage_played" not in p.logs()                   # the others are not ready yet
    assert not R.ready(p)
    for f in ("portugal", "spain", "france"):
        R.t1_ready(p, f, None)
    assert p.logs()[-1] == "tm_espionage_played" and not R.ready(p)
    v = R.view(p, "muslim")
    assert [c["id"] for c in v["hand"]] == [1, 2]
    with pytest.raises(ValueError, match="not a Home card"):
        R.pick(p, "muslim", 2)
    with pytest.raises(ValueError, match="Pick one of the cards"):
        R.pick(p, "muslim", None)
    p.effects.clear()
    R.pick(p, "muslim", 1)
    assert [e[0] if e[0] != "log" else e[1] for e in p.effects] == ["exchange", "save", "tm_espionage_taken"]
    assert "card" not in str(p.effects[-1][2])                     # the public journal does not say which
    assert R.forced_instance(p) == 74 and R.view(p, "france")["forced"] is True
    assert R.ready(p)


def test_nothing_to_take_discards_espionage():
    p = FakePort(hands={"spain": [card(3, "Home", home=True), card(4, "naval", deck="naval")]})
    all_ready(p, {"use": True, "target": "spain"})
    p.effects.clear()
    R.pick(p, "muslim", None)
    assert [e[0] if e[0] != "log" else e[1] for e in p.effects] == ["discard", "save", "tm_espionage_taken"]
    assert p.effects[-1][2]["nothing"] is True and R.forced_instance(p) is None


def test_a_no_or_no_answer_never_holds_the_headlines():
    p = FakePort()
    all_ready(p, {"use": False})
    assert R.ready(p) and "tm_espionage_played" not in p.logs()
    q = FakePort(esp_holder=None)
    all_ready(q)
    assert R.ready(q)


def test_from_turn_2_it_is_decided_with_the_declarations_of_war():
    p = FakePort(turn=2)
    with pytest.raises(ValueError, match="during the declarations of war"):
        R.decide(p, "muslim", True, "spain")
    p._gv["tm_dipl"] = {"turn": 2, "stage": "war"}
    with pytest.raises(ValueError, match="do not hold"):
        R.decide(p, "spain", True, "muslim")
    with pytest.raises(ValueError, match="Pick an opponent"):
        R.decide(p, "muslim", True, "muslim")
    R.decide(p, "muslim", True, "spain")
    assert p.logs() == []                                           # the decision is silent
    p.dipl_done = False
    assert not R.maybe_run(p) and not R.ready(p)
    p.dipl_done = True
    assert R.maybe_run(p) and p.logs() == ["tm_espionage_played"]


def test_too_late_once_the_headlines_are_open():
    p = FakePort(turn=2, headlines=True)
    p._gv["tm_dipl"] = {"turn": 2, "stage": "war"}
    with pytest.raises(ValueError, match="Too late"):
        R.decide(p, "muslim", True, "spain")
    with pytest.raises(ValueError, match="Nothing to confirm"):
        R.t1_ready(FakePort(turn=2), "muslim", None)


def test_turn_1_a_second_ready_is_neither_logged_nor_changes_the_answer():
    """Staging, 16 Dec 2026: France and Spain each showed "is ready for the Headlines"
    twice in the log (a double tap on a phone). The second call is a no-op."""
    p = FakePort(hands={"france": [card(1, "Fleet")]})
    R.t1_ready(p, "muslim", {"use": True, "target": "france"})
    R.t1_ready(p, "muslim", {"use": False})
    R.t1_ready(p, "spain", None)
    R.t1_ready(p, "spain", None)
    assert p.logs().count("tm_t1_ready") == 2
    assert p.game_variables[R.PRIVATE]["use"] is True and p.game_variables[R.PRIVATE]["target"] == "france"

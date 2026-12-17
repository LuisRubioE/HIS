"""TM-074 Espionage in the Headline Phase, before the reveal, the rules alone, through a port kept
in memory (castle/games/tm/espionage.py)."""
import pytest

from app.castle.games.tm import espionage as R


class FakePort:
    game_type_code = "tm"
    status = "active"

    def __init__(self, turn=1, hands=None, esp_holder="muslim", dipl_done=True, headlines=True, subs=None):
        self.current_turn = turn
        self._gv = {}
        self.hands = hands or {}
        self.esp_id = 74
        if esp_holder:
            self.hands.setdefault(esp_holder, []).append(card(74, "Espionage"))
        self.dipl_done = dipl_done
        self.headlines = headlines              # the Headline Phase takes its cards
        self.subs = dict(subs or {})              # faction -> (headline id, support id)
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

    def headlines_pending(self):
        return self.headlines

    def return_submission(self, f):
        if f not in self.subs:
            return False
        self.effects.append(("returned", f, self.subs.pop(f)))
        return True

    def diplomacy_done(self):
        return self.dipl_done

    def logs(self):
        return [e[1] for e in self.effects if e[0] == "log"]


def card(cid, name="c", home=False, deck="main"):
    return {"id": cid, "name": name, "nid": f"TM-{cid}", "cp": 2, "deck_type": deck, "home": home}


def test_the_holder_plays_it_in_the_headline_phase_and_both_choices_go_back():
    """The moderator's ruling of 17 Dec 2026: no "ready" step, no question in the
    Diplomacy Phase; the holder plays it before the reveal."""
    p = FakePort(hands={"france": [card(1, "Fleet"), card(2, "Home", home=True)]},
                 subs={"france": (5, 6), "spain": (7, 8)})
    assert R.view(p, "muslim")["can_play"]["opponents"] == ["portugal", "spain", "france"]
    assert "can_play" not in R.view(p, "france")                    # nobody else is told
    with pytest.raises(ValueError, match="do not hold"):
        R.play(p, "spain", "muslim")
    with pytest.raises(ValueError, match="Pick an opponent"):
        R.play(p, "muslim", "muslim")
    R.play(p, "muslim", "france")
    assert ("returned", "france", (5, 6)) in p.effects and "spain" in p.subs      # only the target's
    assert p.logs() == ["tm_espionage_played"] and p.effects[-1][2]["returned"] == ["france"]
    assert R.submission_problem(p, "france") and R.submission_problem(p, "muslim")
    assert R.submission_problem(p, "spain") is None                  # the others may submit or change
    with pytest.raises(ValueError, match="already been played"):
        R.play(p, "muslim", "spain")
    v = R.view(p, "muslim")
    assert [c["id"] for c in v["hand"]] == [1, 2] and "hand" not in R.view(p, "spain")
    with pytest.raises(ValueError, match="not a Home card"):
        R.pick(p, "muslim", 2)
    with pytest.raises(ValueError, match="Pick one of the cards"):
        R.pick(p, "muslim", None)
    p.effects.clear()
    R.pick(p, "muslim", 1)
    assert [e[0] if e[0] != "log" else e[1] for e in p.effects] == ["exchange", "save", "tm_espionage_taken"]
    assert "card" not in str(p.effects[-1][2])                     # the public journal does not say which
    assert R.forced_instance(p) == 74 and R.view(p, "france")["forced"] is True
    assert R.submission_problem(p, "france") is None and R.submission_problem(p, "muslim") is None
    assert "can_play" not in R.view(p, "france")                    # once a turn: the target may not play it back


def test_the_holders_own_choice_goes_back_too():
    p = FakePort(hands={"spain": [card(1, "Fleet")]}, subs={"muslim": (9, 10)})
    R.play(p, "muslim", "spain")
    assert ("returned", "muslim", (9, 10)) in p.effects and p.effects[-1][2]["returned"] == ["muslim"]


def test_nothing_to_take_discards_espionage():
    p = FakePort(hands={"spain": [card(3, "Home", home=True), card(4, "naval", deck="naval")]})
    R.play(p, "muslim", "spain")
    p.effects.clear()
    R.pick(p, "muslim", None)
    assert [e[0] if e[0] != "log" else e[1] for e in p.effects] == ["discard", "save", "tm_espionage_taken"]
    assert p.effects[-1][2]["nothing"] is True and R.forced_instance(p) is None


def test_only_while_the_headline_phase_takes_its_cards():
    p = FakePort(headlines=False)
    assert "can_play" not in R.view(p, "muslim")
    with pytest.raises(ValueError, match="in the Headline Phase"):
        R.play(p, "muslim", "spain")


def test_the_headlines_open_at_once_on_turn_1_and_after_the_diplomacy_later():
    assert R.ready(FakePort(headlines=False))                       # Turn 1: no "ready" step
    p = FakePort(turn=2, headlines=False, dipl_done=False)
    assert not R.ready(p)
    p.dipl_done = True
    assert R.ready(p)
    q = FakePort(turn=2, headlines=False)                           # an Espionage of the old way, mid-pick
    q._gv["tm_espionage"] = {"turn": 2, "stage": "pick", "by": "muslim", "target": "spain"}
    assert not R.ready(q)

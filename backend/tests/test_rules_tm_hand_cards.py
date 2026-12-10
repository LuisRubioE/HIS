"""The card events that touch the hands (games/tm/events.py): the card a player chooses is
asked in a form that names no card (the page fills it from his own hand) and checked here."""
import pytest

from app.castle import deck_engine as de
from app.castle.games.tm import events as EV
from tests.test_rules_tm_engagement import _board
from tests.test_rules_tm_events import FakeHands


class FakeCards(FakeHands):
    def __init__(self, gv, hands, dice=()):
        super().__init__(gv, dice=dice)
        self.cards = {p: [dict(c) for c in cs] for p, cs in hands.items()}
        self.discarded, self.given, self.shown = [], [], []

    def hand_cards(self, f):
        return [dict(c) for c in self.cards.get(f, [])]

    def _take(self, f, cid):
        c = next(c for c in self.cards[f] if c["id"] == cid)
        self.cards[f].remove(c)
        return c

    def steal_card(self, frm, to):
        if not self.cards.get(frm):
            return False
        c = self.cards[frm].pop(0)
        self.cards.setdefault(to, []).append(c)
        return c["id"]

    def random_card(self, f):
        return self.cards[f][0]["id"] if self.cards.get(f) else None

    def discard_card(self, f, cid):
        self.discarded.append((f, self._take(f, cid)["id"]))

    def give_card(self, frm, to, cid):
        self.cards.setdefault(to, []).append(self._take(frm, cid))
        self.given.append((frm, to, cid))

    def show_hand(self, frm, to):
        self.shown.append((frm, to))
        return len(self.cards.get(frm, []))


C = lambda i, nid="TM-050", home=False: {"id": i, "nid": nid, "name": f"card {i}", "home": home}


def _gv():
    gv = _board()
    gv["tm_vp"] = {"store": {p: [] for p in EV.PLAYERS}, "flags": {}}
    return gv


def test_the_form_names_no_card():
    port = FakeCards(_gv(), {"spain": [C(1), C(2)]})
    p = EV.on_play(port, "TM-083", "TM-083", "spain")
    f = p["form"]["fields"][0]
    assert f["options"] == [] and f["hand"] == {"of": "spain", "exclude": ["home", "bull"]}


def test_missive_gives_a_card_but_not_a_home_card_nor_the_bull():
    port = FakeCards(_gv(), {"spain": [C(1), C(2, home=True), C(3, "TM-130")]})
    EV.on_play(port, "TM-083", "TM-083", "spain")
    for bad in (2, 3, 99):
        with pytest.raises(EV.Refused):
            EV.answer(port, "spain", {"card": [str(bad)], "to": ["france"]})
    EV.answer(port, "spain", {"card": ["1"], "to": ["france"]})
    assert port.given == [("spain", "france", 1)]


def test_kingdom_tribute_with_three_ends_with_the_discard():
    gv = _gv()
    de._tm_set_control(gv["tm_markers"], de._tm_board_def(), "toledo", "castile")
    port = FakeCards(gv, {"spain": [C(1), C(2)]})
    EV.on_play(port, "TM-081", "TM-081", "spain")
    p = EV.answer(port, "spain", {"n": ["3"]})
    while p and p["data"].get("step") == "unrest":
        p = EV.answer(port, p["asks"], {"space": [p["form"]["fields"][0]["options"][0]["value"]]})
    assert p["asks"] == "spain" and p["data"]["step"] == "discard"
    EV.answer(port, "spain", {"card": ["2"]})
    assert port.discarded == [("spain", 2)]


def test_aixa_shows_a_hand_privately_only_with_its_condition():
    port = FakeCards(_gv(), {"muslim": [C(1)], "spain": [C(2)]})
    assert EV.on_play(port, "TM-099", "TM-099", "muslim") is None and not port.shown     # Spain holds no Nasrid home space
    gv = _gv()
    nasrid = next(s for s, sp in de._tm_board_def()["spaces"].items() if sp.get("home") == "nasrid")
    de._tm_set_control(gv["tm_markers"], de._tm_board_def(), nasrid, "castile")
    port = FakeCards(gv, {"muslim": [C(1)], "spain": [C(2)]})
    EV.on_play(port, "TM-099", "TM-099", "muslim")
    EV.answer(port, "muslim", {"look": ["spain"]})
    assert port.shown == [("muslim", "spain")]


def test_jews_expelled_keep_one_discard_the_other():
    port = FakeCards(_gv(), {"spain": [C(1)], "portugal": [C(2)], "france": [C(3)]})
    p = EV.on_play(port, "TM-123", "TM-123", "france")
    assert p["form"]["fields"][0]["hand"]["only"] == [1, 2]
    with pytest.raises(EV.Refused):
        EV.answer(port, "france", {"keep": ["3"]})                        # his own card is not one of the two
    EV.answer(port, "france", {"keep": ["2"]})
    assert port.discarded == [("france", 1)] and {c["id"] for c in port.cards["france"]} == {2, 3}


def test_jews_expelled_played_by_spain_takes_one_of_its_own_at_random():
    port = FakeCards(_gv(), {"spain": [C(1), C(4)], "portugal": [C(2)]})
    p = EV.on_play(port, "TM-123", "TM-123", "spain")
    assert p["form"]["fields"][0]["hand"]["only"] == [1, 2]
    EV.answer(port, "spain", {"keep": ["1"]})
    assert port.discarded == [("spain", 2)]


def test_las_casas_return_or_exchange():
    port = FakeCards(_gv(), {"spain": [C(1)], "france": [C(3), C(5, home=True)]})
    EV.on_play(port, "TM-127", "TM-127", "france")
    EV.answer(port, "france", {"what": ["return"]})
    assert port.given == [("france", "spain", 1)]
    port = FakeCards(_gv(), {"spain": [C(1)], "france": [C(3), C(5, home=True)]})
    EV.on_play(port, "TM-127", "TM-127", "france")
    for bad in (["1"], ["5"], []):
        with pytest.raises(EV.Refused):
            EV.answer(port, "france", {"what": ["exchange"], "give": bad})
    EV.answer(port, "france", {"what": ["exchange"], "give": ["3"]})
    assert port.given == [("france", "spain", 3)] and {c["id"] for c in port.cards["france"]} == {1, 5}


def test_diplomatic_movements_discards_first():
    port = FakeCards(_gv(), {"spain": [C(1), C(2)]})
    p = EV.on_play(port, "TM-072", "TM-072", "spain")
    assert [f["key"] for f in p["form"]["fields"]] == ["discard", "minor"]
    EV.answer(port, "spain", {"discard": ["1"], "minor": [p["form"]["fields"][1]["options"][0]["value"]]})
    assert port.discarded == [("spain", 1)]


def test_the_marks_of_the_cards_automated_lately_are_not_overwritten():
    """A later REGISTRY line once put Kingdom Tribute back to partial: the effective marks."""
    want = {"TM-003": "auto", "TM-033": "auto", "TM-067": "auto", "TM-092": "auto", "TM-081": "auto", "TM-083": "auto",
            "TM-099": "auto", "TM-123": "auto", "TM-127": "auto", "TM-022": "auto", "TM-118": "auto", "TM-130": "auto",
            "TM-107": "auto", "TM-124": "auto", "TM-129": "auto", "TM-013": "auto", "TM-086": "auto", "TM-114": "auto",
            "TM-023": "auto", "TM-117": "auto", "TM-019": "auto", "TM-111": "auto", "TM-011": "auto", "TM-012": "auto"}
    assert {k: EV.REGISTRY[k]["level"] for k in want} == want


def test_a_chosen_discard_may_not_be_a_mandatory_event():
    # the owner's ruling of 4 Dec 2026: a Mandatory Event leaves the hand by a random discard only,
    # never by one the player chooses (TM-072 here; Kingdom Tribute, Espionage and Fez alike)
    m = dict(C(2, "TM-014"), mandatory=True)
    port = FakeCards(_gv(), {"spain": [C(1), m]})
    p = EV.on_play(port, "TM-072", "TM-072", "spain")
    assert "mandatory" in p["form"]["fields"][0]["hand"]["exclude"]
    minor = [p["form"]["fields"][1]["options"][0]["value"]]
    with pytest.raises(EV.Refused):
        EV.answer(port, "spain", {"discard": ["2"], "minor": minor})
    EV.answer(port, "spain", {"discard": ["1"], "minor": minor})
    assert port.discarded == [("spain", 1)]

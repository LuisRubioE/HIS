"""Castles of Sand: the real cards on the Noble boards, the open hands of the powers
without a player and the 1110 nobles (games/cos/noble_cards.py; Daniel Hartsig, 30 Dec 2026)."""
import collections

import pytest

from app.castle import models as cm
from app.castle.games.cos import board as COSB, noble_cards as NC, nobles as N
from app.castle.games.cos.relations import MINORS


@pytest.fixture
def table(new_game, db, player_api, users):
    """A new game, whose player each power is, and shortcuts."""
    g = new_game("cos")

    class T:
        id = g["id"]

        def game(self):
            db.expire_all()
            return db.get(cm.CastleGame, self.id)

        def gv(self):
            return self.game().game_variables

        def slots(self, b):
            return self.gv()["cos_nobles"].get(f"nobles-{b}") or {}

        def ops(self, *ops, by="byzantium", ok=True):
            r = _caller(self, by)("POST", f"/games/{self.id}/cos/nobles?faction={by}", json={"ops": list(ops)}, ok=False)
            assert r.status_code == 200, r.text
            out = r.json()
            assert not (ok and out["refused"]), out["refused"]
            return out

        def card(self, power, deck, name=None):
            """A card of that deck put in the power's hand."""
            game = self.game()
            pl = next(p for p in game.players if p.faction == power)
            i = next(i for i in db.query(cm.CastleGameCardInstance).filter_by(game_id=self.id, deck_type=deck, state="in_deck")
                     if name is None or i.card.name == name)
            i.state, i.held_by_player_id = "in_hand", pl.id
            db.commit()
            return i.id

        def bonus(self):
            """Tony of Falworth, the noble among the Titles, out of the deck: the title drawn next is a title."""
            i = next(i for i in db.query(cm.CastleGameCardInstance).filter_by(game_id=self.id, deck_type="title", state="in_deck")
                     if NC.kind(i.card) == "noble")
            return self.card("seljuk", "title", i.card.name)

        def state(self, iid):
            db.expire_all()
            i = db.get(cm.CastleGameCardInstance, iid)
            return i.state, (next((p.faction for p in i.game.players if p.id == i.held_by_player_id), None))
    t = T()

    def _caller(t, power):
        uid = next(p.user_id for p in t.game().players if p.faction == power)
        return player_api(next(n for n, u in users.items() if u["id"] == uid))
    return t


def test_the_nobles_of_1110_are_on_their_boards(table):
    gv = table.gv()
    n = {b[7:]: len(s) for b, s in gv["cos_nobles"].items() if s}
    assert n == {"byzantium": 11, "antioch": 4, "fatimids": 6, "seljuk": 6, "artoquids": 3, "jerusalem": 4,
                 "tripoli": 1, "holy": 1}
    head = table.slots("byzantium")["1"]
    assert head["name"] == "Levant Noble (P4 S5 T2)" and [m["name"] for m in head["mods"]] == ["Faction Head (P+3 S+2 T+1)"]
    assert N.totals(head) == {"P": 7, "S": 7, "T": 3}
    treasurer = table.slots("byzantium")["4"]
    assert [(m["kind"], m["name"]) for m in treasurer["mods"]] == [
        ("office", "Treasurer (P+1 S+1)"), ("title", "Title of Constantinople")]
    # the events with them: the Holy Lance, the True Cross, Tripoli's Genoese Assistance
    assert "Holy Lance" in [m["name"] for s in table.slots("antioch").values() for m in s["mods"]
                            if any(x["name"].startswith("Marshall") for x in s["mods"])]
    assert "True Cross" in [m["name"] for m in table.slots("jerusalem")["1"]["mods"]]
    assert "Genoese Assistance Available" in [m["name"] for m in table.slots("tripoli")["1"]["mods"]]
    # each with 3 econ, its units in its own slot, and no counter twice
    on = collections.defaultdict(list)
    for m in gv["cos_board"]["pieces"]:
        if m["b"].startswith("nobles-"):
            on[m["b"], N.slot_at(m["b"], m["x"], m["y"])].append(m["p"])
    assert all("econ-3" in on[f"nobles-{p}", int(k)] for p in N.SLOTS for k in table.slots(p))
    assert {"byz-1", "a1-029"} <= set(on["nobles-byzantium", 4])
    assert sorted(p for p in on["nobles-holy", 1] if p.startswith("econ")) == ["econ-10", "econ-10", "econ-5"]
    many = collections.Counter(m["p"] for m in gv["cos_board"]["pieces"])
    assert not [(p, k) for p, k in many.items() if COSB.cap(p) and k > COSB.cap(p)]
    assert set(k for (b, k) in on if b == "nobles-byzantium") == set(range(1, 12))


def test_the_powers_without_a_player_have_open_hands(table):
    hands = table.gv()["cos"]["npp_hands"]
    assert set(hands) == set(MINORS)
    for p in MINORS:
        names = [c["name"].split(" (")[0] for c in hands[p]]
        assert names[:2] == ["Faction Head", "Faction Regent"] and all(table.state(c["id"])[0] == "npp_hand" for c in hands[p])
    assert "Title of Palmyra" in [c["name"] for c in hands["damascus"]]


def test_a_noble_a_royal_an_office_and_a_title(table, db):
    noble, title = table.card("antioch", "levant"), table.card("antioch", "title", "Title of Tyre")
    r = table.ops({"op": "play", "card": noble, "board": "nobles-antioch"}, by="antioch")
    assert "takes" in r["lines"][0] and table.state(noble) == ("on_noble", None)
    slot = table.slots("antioch")["5"]
    assert slot["inst"] == noble and slot["base"] == N.parse_stats(slot["name"])
    # the Regent on him, then the Chancellor of his hand in its place: one Faction card a noble
    hand = {i.card.name.split(" (")[0]: i.id for i in db.query(cm.CastleGameCardInstance)
            .filter_by(game_id=table.id, state="in_hand", deck_type="faction") if i.held_by_player.faction == "antioch"}
    assert set(hand) == {"Faction Regent", "Chancellor"}        # the four others are on the 1110 nobles
    table.ops({"op": "play", "card": hand["Faction Regent"], "board": "nobles-antioch", "slot": 5},
              {"op": "play", "card": title, "board": "nobles-antioch", "slot": 5}, by="antioch")
    r = table.ops({"op": "play", "card": hand["Chancellor"], "board": "nobles-antioch", "slot": 5}, by="antioch")
    assert "back to the hand of" in r["lines"][1]
    assert [m["kind"] for m in table.slots("antioch")["5"]["mods"]] == ["title", "office"]
    assert table.state(hand["Faction Regent"]) == ("in_hand", "antioch")
    # disbanded: the noble into his deck, the title and the office to the hand
    r = table.ops({"op": "disband", "board": "nobles-antioch", "slot": 5}, by="antioch")
    assert "shuffled into the Levant Nobles deck" in r["lines"][0]
    assert table.state(noble)[0] == "in_deck" and table.state(title) == ("in_hand", "antioch")
    assert table.state(hand["Chancellor"]) == ("in_hand", "antioch") and "5" not in table.slots("antioch")


def test_an_event_on_a_noble_is_also_in_ongoing_events(table):
    ev = table.card("jerusalem", "response")
    table.ops({"op": "play", "card": ev, "board": "nobles-jerusalem", "slot": 2}, by="jerusalem")
    assert table.state(ev)[0] == "in_play"
    k = [m.get("inst") for m in table.slots("jerusalem")["2"]["mods"]].index(ev)
    # to another noble, then off: to the discard pile (a unique one out of play)
    table.ops({"op": "play", "card": ev, "board": "nobles-jerusalem", "slot": 3}, by="jerusalem")
    assert ev not in [m.get("inst") for m in table.slots("jerusalem")["2"]["mods"]] and k == 1
    table.ops({"op": "take", "board": "nobles-jerusalem", "slot": 3, "k": 1}, by="jerusalem")
    assert table.state(ev)[0] in ("discarded", "removed")


def test_only_its_player_plays_a_card_of_a_hand(table):
    noble = table.card("antioch", "levant")
    r = table.ops({"op": "play", "card": noble, "board": "nobles-byzantium"}, by="byzantium", ok=False)
    assert r["refused"] == ["That card is not in your hand"] and table.state(noble) == ("in_hand", "antioch")
    r = table.ops({"op": "play", "card": 999999, "board": "nobles-byzantium"}, ok=False)
    assert r["refused"] == ["No such card in this game"]
    offered = [i for ids in table.gv()["cos"]["offers"].values() for i in ids]
    mine = table.gv()["cos"]["offers"]["byzantium"][0]
    assert mine in offered
    assert "opening choice" in table.ops({"op": "play", "card": mine, "board": "nobles-byzantium", "slot": 1}, ok=False)["refused"][0]


def test_a_minor_power_raises_its_head(table):
    """Activating a Minor Power: draw a Levant noble, assign it the power's Head; then its titles."""
    tony = table.bonus()
    head = next(c["id"] for c in table.gv()["cos"]["npp_hands"]["aleppo"] if "Head" in c["name"])
    table.ops({"op": "draw", "deck": "levant", "board": "nobles-aleppo"},
              {"op": "play", "card": head, "board": "nobles-aleppo", "slot": 1},
              {"op": "draw", "deck": "title", "board": "nobles-aleppo"}, by="seljuk")
    slot, hand = table.slots("aleppo")["1"], table.gv()["cos"]["npp_hands"]["aleppo"]
    assert slot["mods"][0]["kind"] == "royal" and [c["deck"] for c in hand] == ["faction", "title"]
    regent, title = hand[0]["id"], hand[1]["id"]
    table.ops({"op": "play", "card": title, "board": "nobles-aleppo", "slot": 1},
              {"op": "play", "card": regent, "board": "nobles-aleppo", "slot": 1}, by="seljuk")
    # the Head he had is in Aleppo's hand again; disbanded, everything is
    assert [c["id"] for c in table.gv()["cos"]["npp_hands"]["aleppo"]] == [head]
    table.ops({"op": "disband", "board": "nobles-aleppo", "slot": 1}, by="seljuk")
    assert {c["id"] for c in table.gv()["cos"]["npp_hands"]["aleppo"]} == {head, regent, title}
    table.ops({"op": "return", "card": title}, by="seljuk")
    assert table.state(title)[0] == "in_deck"
    t = table.card("seljuk", "title")
    table.ops({"op": "give", "card": t, "power": "mosul"}, by="seljuk")
    assert table.state(t)[0] == "npp_hand" and t in [c["id"] for c in table.gv()["cos"]["npp_hands"]["mosul"]]
    # the noble among the Titles takes a slot of his own, never another's
    table.ops({"op": "draw", "deck": "levant", "board": "nobles-mosul"}, {"op": "give", "card": tony, "power": "mosul"}, by="seljuk")
    r = table.ops({"op": "play", "card": tony, "board": "nobles-mosul", "slot": 1}, by="seljuk", ok=False)
    assert "slot 1 holds" in r["refused"][0]
    table.ops({"op": "play", "card": tony, "board": "nobles-mosul"}, by="seljuk")
    assert table.slots("mosul")["2"]["inst"] == tony
    r = table.ops({"op": "draw", "deck": "title", "board": "nobles-antioch"}, by="seljuk", ok=False)
    assert "from the hand panel" in r["refused"][0]


def test_a_noble_moves_with_his_cards_and_his_stack(table):
    before = [m for m in table.gv()["cos_board"]["pieces"] if m["b"] == "nobles-byzantium" and N.slot_at(m["b"], m["x"], m["y"]) == 4]
    table.ops({"op": "move", "board": "nobles-byzantium", "slot": 4, "to_board": "nobles-antioch", "to_slot": 6})
    slot = table.slots("antioch")["6"]
    assert slot["owner"] == "byzantium" and "4" not in table.slots("byzantium") and len(slot["mods"]) == 2
    after = {m["id"]: N.slot_at(m["b"], m["x"], m["y"]) for m in table.gv()["cos_board"]["pieces"] if m["b"] == "nobles-antioch"}
    assert before and all(after.get(m["id"]) == 6 for m in before)
    office = slot["mods"][0]["inst"]
    table.ops({"op": "disband", "board": "nobles-antioch", "slot": 6}, by="antioch")
    assert table.state(office) == ("in_hand", "byzantium")          # his cards go home, wherever he was
    table.ops({"op": "move", "board": "nobles-byzantium", "slot": 1, "to_slot": 4})
    assert table.slots("byzantium")["4"]["owner"] is None


def test_by_hand_still_works_and_does_not_lose_a_card(table):
    r = table.ops({"op": "mod", "board": "nobles-byzantium", "slot": 1, "name": "Injury (P0 S0 T-1)"})
    assert not r["refused"] and N.totals(table.slots("byzantium")["1"])["T"] == 2
    for op in ({"op": "clear", "board": "nobles-byzantium", "slot": 1},
               {"op": "unmod", "board": "nobles-byzantium", "slot": 1, "k": 0}):
        assert "is a card in play" in table.ops(op, ok=False)["refused"][0]
    table.ops({"op": "take", "board": "nobles-byzantium", "slot": 1, "k": 1})
    assert len(table.slots("byzantium")["1"]["mods"]) == 1
    assert "nobles on the boards already" in table.ops({"op": "setup"}, ok=False)["refused"][0]


def test_an_older_game_gets_its_open_hands_and_may_load_the_nobles(table, db):
    """A game from before 30 Dec 2026: no cards on the boards, no open hand."""
    import copy
    game = table.game()
    gv = copy.deepcopy(game.game_variables)
    for i in db.query(cm.CastleGameCardInstance).filter_by(game_id=game.id):
        if i.state in (NC.ON, NC.NPP):
            i.state = "in_deck"
            if i.card.is_home_card:
                i.state = "in_hand"
                i.held_by_player_id = next(p.id for p in game.players if p.faction == i.card.home_card_faction)
    gv["cos_nobles"] = {}
    gv["cos"].pop("npp_hands")
    gv["cos_board"]["pieces"] = [m for m in gv["cos_board"]["pieces"] if not m["b"].startswith("nobles-")]
    game.game_variables = gv
    db.commit()
    r = table.ops({"op": "seat", "board": "nobles-minors", "slot": 1, "name": "Noble (P1 S1 T1)", "owner": "edessa"})
    assert set(r["npp_hands"]) == set(MINORS)
    table.ops({"op": "clear", "board": "nobles-minors", "slot": 1})
    r = table.ops({"op": "setup"})
    assert "36 nobles" in r["lines"][0] and "not placed" not in r["lines"][0]


def test_a_card_that_leaves_by_another_way_leaves_the_noble(table, db, admin_api):
    slot = next(s for s in table.slots("jerusalem").values() if any(m["name"] == "True Cross" for m in s["mods"]))
    iid = next(m["inst"] for m in slot["mods"] if m["name"] == "True Cross")
    admin_api("POST", f"/games/{table.id}/active-events/{iid}/resolve", json={"action": "remove"})
    assert not any(m.get("inst") == iid for s in table.slots("jerusalem").values() for m in s["mods"])


def test_the_cost_of_a_card_and_what_an_event_gives(table):
    title, ev = table.card("seljuk", "title", "Title of Tyre"), table.card("seljuk", "response")
    before = table.gv()["cos"]["cp"]["seljuk"]
    r = table.ops({"op": "play", "card": title, "board": "nobles-seljuk", "slot": 1, "pay": True},
                  {"op": "play", "card": ev, "board": "nobles-seljuk", "slot": 1},
                  {"op": "adjust", "board": "nobles-seljuk", "slot": 1, "k": 2, "d": {"T": 2}}, by="seljuk")
    assert "2 CP paid" in r["lines"][1] and table.gv()["cos"]["cp"]["seljuk"] == before - 2
    assert N.totals(table.slots("seljuk")["1"]) == {"P": 7, "S": 5, "T": 3}


def test_an_event_on_a_noble_says_what_it_gives():
    class C:
        deck_type = "response"
    def of(name, text):
        c = C(); c.name, c.description = name, text
        return NC._delta(c)
    assert of("Marriage", "Play it.\nWhile assigned:\nP +2 S +1\n\nRarity: Unique") == {"P": 2, "S": 1, "T": 0}
    assert of("Shave", "While assigned:\nP: -1\n\nRarity: Rare") == {"P": -1, "S": 0, "T": 0}
    assert of("Lance", "While assigned:\nIf this power controls a Patriarch, P +1") == {"P": 0, "S": 0, "T": 0}

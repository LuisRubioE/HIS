"""TM Ransom and War Segments (9.3, 9.4): the rules alone, through a port kept
in memory (castle/games/tm/diplomacy.py), and once through the API and the
database, for the branches the scripted games rarely reach.

The port records every effect in order: the rules must save the board, write
the journal, roll and move cards in the order they always did, or the journal
(and the VP worked out on every save) would change."""
import copy

import pytest

from app.castle import models as cm
from app.castle.deck_engine import _tm_board_def
from app.castle.games.tm import diplomacy as R


class FakePort:
    game_type = "tm"

    def __init__(self, turn=2, hands=None, pool=0, dice=(), espionage=None, tordesillas=False, gv=None):
        self.turn = turn
        self._gv = gv if gv is not None else {"tm_board": True,
                                              "tm_markers": copy.deepcopy(_tm_board_def()["initial"])}
        self.hands = hands or {}                     # faction -> [card dict]
        self.pool = pool
        self.dice = list(dice)
        self.esp = espionage                         # (holder, card id) or None
        self.tordesillas = tordesillas
        self.effects = []
        self.decided = None

    @property
    def gv(self):
        return self._gv

    def save_gv(self, gv):
        self._gv = gv
        self.effects.append(("save",))

    def log(self, uid, uname, action_type, data, card_instance_id=None):
        self.effects.append(("log", action_type, data, card_instance_id))

    def has_player(self, f):
        return f in R.ORDER

    def hand(self, f):
        return list(self.hands.get(f, []))

    def give(self, cid, to):
        for f, h in list(self.hands.items()):
            for c in list(h):
                if c["id"] == cid:
                    h.remove(c)
                    self.hands.setdefault(to, []).append(c)
        self.effects.append(("give", cid, to))

    def discard(self, ids):
        for h in self.hands.values():
            h[:] = [c for c in h if c["id"] not in ids]
        self.effects.append(("discard", tuple(ids)))

    def draw_naval(self, f):
        if not self.pool:
            return None
        self.pool -= 1
        self.effects.append(("draw", f))
        return 900 + self.pool

    def reveal_resource(self, cid, f, uid, uname):
        self.effects.append(("reveal", cid, f))

    def draw_main(self, f, uid=None, uname=""):
        self.effects.append(("draw_main", f))
        return True

    def naval_pool(self):
        return self.pool

    def die(self, why):
        self.effects.append(("die", why))
        return self.dice.pop(0)

    def choice(self, items, key, why):
        self.effects.append(("choice", why))
        return sorted(items, key=key)[0]

    def tordesillas_played(self):
        return self.tordesillas

    def negotiation_done(self):
        return True

    def headlines_started(self):
        return False

    def espionage_holder(self):
        return self.esp[0] if self.esp else None

    def espionage_card_id(self):
        return self.esp[1] if self.esp else None

    def espionage_decide(self, f, use, target):
        self.decided = (f, use, target)
        self.effects.append(("espionage", f, use, target))

    def logs(self):
        return [e[1] for e in self.effects if e[0] == "log"]


def card(cid, name="c", cp=2, deck="main", home=False, mandatory=False, nid=None):
    return {"id": cid, "name": name, "nid": nid or f"TM-{cid}", "cp": cp, "deck_type": deck,
            "home": home, "mandatory": mandatory}


def captured(port, lid="joao_ii", captor="spain"):
    for m in port.gv["tm_markers"]:
        if m.get("kind") == "leader" and m.get("id") == lid:
            m["space"] = f"dungeon.{captor}"
    return port


def kinds(port):
    return [e[0] if e[0] != "log" else e[1] for e in port.effects]


# ── Ransom Segment ──────────────────────────────────────────────────────────

def test_a_ransom_paid_with_a_resource_goes_to_the_captor_and_the_leader_home():
    p = captured(FakePort(hands={"portugal": [card(7, deck="naval", name="naval A"), card(3, deck="caravan"),
                                              card(5)]}))
    st = R.state(p)
    assert st["stage"] == "ransom" and st["captives"][0]["owner"] == "portugal"
    p.effects.clear()
    R.ransom(p, "portugal", "joao_ii", "pay", pay="resource", key="lisbon")
    # picked at random among resources only, by id; given; the board saved; then the journal
    assert kinds(p)[:4] == ["choice", "give", "save", "tm_ransom_paid"]
    paid = next(e for e in p.effects if e[0] == "log" and e[1] == "tm_ransom_paid")
    assert paid[2]["type"] == "resource" and paid[2]["captor"] == "spain" and paid[3] == 3
    assert ("give", 3, "spain") in p.effects
    leader = next(m for m in p.gv["tm_markers"] if m.get("id") == "joao_ii")
    assert leader["space"] == "lisbon"
    # nobody left to ransom nor roll for: the War Segment opens
    assert p.gv["tm_dipl"]["stage"] == "war" and "tm_dipl_war_started" in p.logs()


def test_a_ransom_card_is_never_a_home_card_and_needs_a_controlled_key():
    p = captured(FakePort(hands={"portugal": [card(1, home=True), card(2, deck="naval")]}))
    with pytest.raises(ValueError, match="not a Home card"):
        R.ransom(p, "portugal", "joao_ii", "pay", pay="card", card_id=1)
    with pytest.raises(ValueError, match="not a Home card"):
        R.ransom(p, "portugal", "joao_ii", "pay", pay="card", card_id=2)        # a resource is not a card
    with pytest.raises(ValueError, match="home key his power controls"):
        R.ransom(p, "portugal", "joao_ii", "pay", pay="resource", key="toledo")
    with pytest.raises(ValueError, match="Not yours"):
        R.ransom(p, "france", "joao_ii", "keep")


def test_the_captor_releases_before_any_roll_only():
    p = captured(FakePort())
    with pytest.raises(ValueError, match="Only the captor"):
        R.ransom(p, "portugal", "joao_ii", "release")
    R.ransom(p, "spain", "joao_ii", "release")
    st = p.gv["tm_dipl"]
    assert st["captives"][0]["status"] == "released" and "tm_leader_released" in p.logs()
    leader = next(m for m in p.gv["tm_markers"] if m.get("id") == "joao_ii")
    assert not leader["space"].startswith("dungeon.")


def test_a_kept_leader_the_captor_rolls_for_and_takes_a_resource():
    p = captured(FakePort(pool=2, dice=[3]))                  # 3 + battle 2 = 5: a benefit
    R.ransom(p, "portugal", "joao_ii", "keep")
    with pytest.raises(ValueError, match="Not your captive"):
        R.benefit(p, "portugal", "joao_ii", "roll")
    R.benefit(p, "spain", "joao_ii", "roll")
    assert p.gv["tm_dipl"]["captives"][0]["roll"] == {"die": 3, "battle": 2, "total": 5, "ok": True}
    assert p.gv["tm_dipl"]["stage"] == "ransom"               # the benefit is still to take
    p.effects.clear()
    R.benefit(p, "spain", "joao_ii", "resource")
    # the card is drawn, the journal says so, then it is revealed
    assert kinds(p)[:3] == ["draw", "tm_captive_benefit", "reveal"]
    assert p.gv["tm_dipl"]["stage"] == "war"


def test_no_benefit_on_a_low_roll_and_none_from_an_empty_pool():
    p = captured(FakePort(pool=0, dice=[2, 6]))
    R.ransom(p, "portugal", "joao_ii", "keep")
    R.benefit(p, "spain", "joao_ii", "roll")                  # 2 + 2 = 4
    assert p.gv["tm_dipl"]["stage"] == "war"
    with pytest.raises(ValueError, match="The Ransom Segment is not open"):
        R.benefit(p, "spain", "joao_ii", "resource")
    q = captured(FakePort(pool=0, dice=[6]))
    R.ransom(q, "portugal", "joao_ii", "keep")
    R.benefit(q, "spain", "joao_ii", "roll")
    with pytest.raises(ValueError, match="naval pool is empty"):
        R.benefit(q, "spain", "joao_ii", "resource")


# ── War Segment ─────────────────────────────────────────────────────────────

def war(port):
    R.state(port)
    assert port.gv["tm_dipl"]["stage"] == "war"
    return port


def test_turns_go_in_impulse_order_and_none_is_a_turn():
    p = war(FakePort())
    with pytest.raises(ValueError, match="Muslim's turn"):
        R.declare(p, "portugal", [], [])
    for f in R.ORDER:
        R.declare(p, f, [], [])
    assert p.logs().count("tm_dow_none") == 4 and p.gv["tm_dipl"]["stage"] == "done"
    assert R.done(p)


def test_portugal_castile_costs_follow_the_treaties():
    def at_peace(**flags):                       # the map starts with Portugal and Castile at war
        ms = [m for m in copy.deepcopy(_tm_board_def()["initial"])
              if not (m.get("type") == "allied" and m.get("space") == "dip.portugal.spain")]
        return dict(flags, tm_board=True, tm_markers=ms)

    def cost(**kw):
        p = war(FakePort(**kw))
        R.declare(p, "muslim", [], [])
        return next(o["cost"] for o in R.dow_options(p, "portugal") if o["target"] == "spain")
    assert cost(gv=at_peace()) == 1
    assert cost(gv=at_peace(peace_alcacovas=True)) == 4
    assert cost(gv=at_peace(), tordesillas=True) == 6
    p = war(FakePort())
    R.declare(p, "muslim", [], [])
    assert not [o for o in R.dow_options(p, "portugal") if o["target"] == "spain"]     # already at war


def test_a_declaration_is_paid_in_full_unless_with_war_preparations():
    hands = {"muslim": [card(1, cp=1), card(2, cp=1, mandatory=True), card(3, cp=3, home=True)]}
    p = war(FakePort(hands=hands))
    opt = next(o for o in R.dow_options(p, "muslim") if o["by"] == "north_africa" and o["target"] == "france")
    assert opt["cost"] == 2
    with pytest.raises(ValueError, match="not Home cards or Mandatory"):
        R.declare(p, "muslim", [{"by": "north_africa", "target": "france"}], [1, 2])
    with pytest.raises(ValueError, match="cost 2 CP; the cards chosen give 1"):
        R.declare(p, "muslim", [{"by": "north_africa", "target": "france"}], [1])
    q = war(FakePort(hands={"muslim": [card(9, cp=1, nid=R.WAR_PREPARATIONS)]}))
    q.effects.clear()
    R.declare(q, "muslim", [{"by": "north_africa", "target": "france"}], [9])
    assert kinds(q)[:4] == ["discard", "draw_main", "save", "tm_dow"]
    assert next(e for e in q.effects if e[0] == "log" and e[1] == "tm_dow")[2]["drew"] is True
    assert R.relation(q.gv, "north_africa", "france") == "war"


def test_a_minor_declared_on_is_resolved_and_the_winner_intervenes():
    hands = {"portugal": [card(1, cp=3)]}
    p = war(FakePort(hands=hands, dice=[1, 6, 2]))       # Venice: France, Spain, Muslim roll (not the declarer)
    R.declare(p, "muslim", [], [])
    p.effects.clear()
    R.declare(p, "portugal", [{"by": "portugal", "target": "venice"}], [1])
    # Venice's Activate powers but the declarer, in tie order: France 1 + 2, Spain 6 + 0, Muslim 2 + 1
    assert [e[1] for e in p.effects if e[0] == "die"] == ["TM 9.4 intervention in venice: france",
                                                          "TM 9.4 intervention in venice: spain",
                                                          "TM 9.4 intervention in venice: muslim"]
    w = p.gv["tm_dipl"]["war"]
    assert w["step"] == "intervene" and w["cur"]["winner"] == "spain"
    with pytest.raises(ValueError, match="Nothing to answer"):
        R.intervene(p, "france", True)
    R.intervene(p, "spain", True)
    assert R.minors(p.gv)["venice"]["control"] == "spain" and R.relation(p.gv, "spain", "portugal") == "war"
    assert R.relation(p.gv, "spain", "venice") == "allied"
    assert p.gv["tm_dipl"]["war"]["idx"] == 2 and p.gv["tm_dipl"]["war"]["step"] == "declare"
    mins = R.minors(p.gv)
    assert mins["venice"]["infl"]["portugal"] == 0 and "portugal" in mins["venice"]["banned"]


def test_the_declarations_no_longer_ask_about_espionage():
    """Since 17 Dec 2026 Espionage is played in the Headline Phase: an answer sent with the
    declarations (an old page) is ignored, and Espionage may pay like any card."""
    hands = {"muslim": [{"id": 74, "name": "Espionage", "nid": "TM-074", "cp": 2, "deck_type": "main",
                         "home": False, "mandatory": False}]}
    p = war(FakePort(hands=hands, espionage=("muslim", 74)))
    R.declare(p, "muslim", [], [], espionage={"use": True, "target": "france"})
    assert not any(e[0] == "espionage" for e in p.effects)


def test_view_shows_the_owner_his_ransom_choices():
    p = captured(FakePort(hands={"portugal": [card(1, name="Fleet"), card(2, deck="naval"), card(3, home=True)]}))
    v = R.view(p, "portugal")
    assert v["ransom_cards"] == [{"id": 1, "name": "Fleet"}] and v["has_resource"] is True
    assert v["captives"][0]["keys"][0]["id"] in ("lisbon", "coimbra", "oporto", "ceuta")
    assert "ransom_cards" not in R.view(p, "spain")


# ── once through the API and the database ───────────────────────────────────

def test_a_resource_ransom_through_the_api(new_game, player_api, db):
    g = new_game("tm")
    game = db.get(cm.CastleGame, g["id"])
    gv = dict(game.game_variables or {})
    ms = copy.deepcopy(_tm_board_def()["initial"])
    for m in ms:
        if m.get("kind") == "leader" and m.get("id") == "joao_ii":
            m["space"] = "dungeon.spain"
    gv.update(tm_board=True, tm_markers=ms)
    game.game_variables = gv
    game.current_turn = 2
    db.add(cm.CastleDiplomacyPhase(game_id=game.id, turn_number=2, status="completed"))
    seats = {p.faction: p for p in game.players}
    res = cm.CastleCard(game_type_code="tm", card_natural_id=f"TM-R{game.id}", name="naval test",
                        card_type="resource", deck_type="naval", ops_value=2)
    db.add(res)
    db.flush()
    inst = cm.CastleGameCardInstance(game_id=game.id, card_id=res.id, deck_type="naval", state="in_hand",
                                     held_by_player_id=seats["portugal"].id)
    db.add(inst)
    db.commit()
    iid = inst.id

    p2 = player_api("p2")                                     # Portugal
    v = p2("GET", f"/games/{g['id']}/tm/diplomacy", params={"faction": "portugal"}).json()
    assert v["stage"] == "ransom" and v["has_resource"] is True
    p2("POST", f"/games/{g['id']}/tm/diplomacy/ransom", params={"faction": "portugal"},
       json={"leader": "joao_ii", "action": "pay", "pay": "resource", "key": "lisbon"})
    db.expire_all()
    i = db.get(cm.CastleGameCardInstance, iid)
    assert i.held_by_player_id == seats["spain"].id and i.state == "in_hand"
    line = db.query(cm.CastleActionLog).filter_by(game_id=g["id"], action_type="tm_ransom_paid").one()
    assert line.card_instance_id == iid and line.action_data["type"] == "resource"
    assert line.action_data["space"] == "Lisbon"
    g2 = db.get(cm.CastleGame, g["id"])
    assert next(m for m in g2.game_variables["tm_markers"] if m.get("id") == "joao_ii")["space"] == "lisbon"
    assert g2.game_variables["tm_dipl"]["stage"] == "war"


def test_two_powers_newly_at_war_part_where_they_share_a_space():
    """9.4 Intervention: "If units from those powers share a space, displace all units that are
    not in a space their power controls (12.5)"; the owner's ruling of 19 Dec 2026 extends it
    to the events that put allies at war (TM-037, Ferrante's Naples)."""
    from app.castle.games.tm import events as EV
    from app.castle.games.tm import engagement as E
    gv = {"tm_board": True, "tm_markers": copy.deepcopy(_tm_board_def()["initial"])}
    ms = gv["tm_markers"]
    ms.append(EV.unit_marker("france", "reg", "valladolid"))      # Castile's: the French go
    ms.append(EV.unit_marker("aragon", "reg", "bayonne"))         # France's: the Aragonese go
    ms.append(EV.unit_marker("aragon", "reg", "milan"))           # neither's: both go
    ms.append(EV.unit_marker("france", "reg", "milan"))
    ms.append(EV.unit_marker("aragon", "reg", "toulouse"))        # no French unit there: stays
    lines = EV.separate_at_war(gv, 1, "france", "spain")
    at = lambda s: {E._power(m) for m in ms if m.get("space") == s and m.get("kind") == "unit"}
    assert "france" not in at("valladolid") and "castile" in at("valladolid")
    assert "aragon" not in at("bayonne") and "france" in at("bayonne")
    assert not ({"aragon", "france"} & at("milan"))
    assert "aragon" in at("toulouse")
    assert len(lines) == 4 and all(": " in x for x in lines)
    assert EV.separate_at_war(gv, 1, "castile", "aragon") == []             # one player: never


def test_the_muslim_may_not_bring_in_an_ally_of_the_declarer():
    """9.4 1a lets the Muslim bring his other power into a war on one of them, but never against
    its ally: 9.4 bars a war on an ally, and 1a does not say "even if they were allied" (the
    owner's ruling, 19 Dec 2026)."""
    def at_france_turn(allied):
        p = war(FakePort(hands={"france": [card(1, cp=4)]}))
        if allied:
            R._set_relation(p.gv, "france", "north_africa", "allied")
        R.declare(p, "muslim", [], [])
        R.declare(p, "portugal", [], [])
        R.declare(p, "spain", [], [])
        R.declare(p, "france", [{"by": "france", "target": "nasrid"}], [1])
        return p
    q = at_france_turn(False)                                         # without the alliance: he is asked
    assert q.gv["tm_dipl"]["war"]["step"] == "muslim_join"
    p = at_france_turn(True)
    assert p.gv["tm_dipl"]["war"]["step"] != "muslim_join"
    assert R.relation(p.gv, "france", "north_africa") == "allied" and R.relation(p.gv, "france", "nasrid") == "war"

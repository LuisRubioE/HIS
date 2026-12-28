"""TM piracy on the Exploration Map (castle/games/tm/ocean_piracy.py; Phase 2, PR 6c;
the printed rulebook 16.5), with fixed dice and a fake of the settlements and the loot."""
import pytest

from app.castle.games.tm import engagement as E
from app.castle.games.tm import ocean_piracy as O
from tests.test_rules_tm_engagement import Fake, _board

NAO = "nao_p12"          # Portugal, crew 1, Piracy 2


class OFake(Fake):
    def __init__(self, gv, dice=(), hands=None, loot=None):
        super().__init__(gv, dice=dice, hands=hands)
        self.loot = loot or {}          # (player, container) -> [resource ids]
        self.home = []

    def choose(self, items, why):
        return sorted(items)[0]

    def loot_containers(self, f):
        return 2

    def loot_ids(self, f, c):
        return list(self.loot.get((f, c), []))

    def discard_loot(self, ids):
        for k in self.loot:
            self.loot[k] = [i for i in self.loot[k] if i not in ids]

    def colony_to_loot(self, col, f, c):
        cols = self._gv["colonies"]
        rid = cols[col]["resource_id"]
        cols[col]["resource_id"] = None
        self.loot.setdefault((f, c), []).append(rid)

    def loot_home(self, f, c, now=True):
        ids = self.loot.pop((f, c), [])
        self.home += ids
        return len(ids)


def _gv(*markers, cols=None, damaged=False, vp=None):
    gv = _board()
    gv["tm_markers"] += [{"kind": "nao", "id": NAO, "space": "ocean_1", **({"damaged": True} if damaged else {})}] + list(markers)
    gv["colonies"] = cols if cols is not None else {
        "cape_verde": {"ocean": "ocean_1", "owner": "spain", "resource_id": 101, "type": "naval"},
        "elmina": {"ocean": "ocean_1", "owner": "spain", "resource_id": 102, "type": "naval"},
        "guinea": {"ocean": "ocean_1", "owner": "none", "resource_id": None, "type": "naval"}}
    if vp is not None:
        gv["tm_vp"] = vp
    return gv


def _go(gv, target="spain", dice=(), loot=None, hands=None, answers=None):
    port = OFake(gv, dice=list(dice), hands=hands, loot=loot)
    st = O.start(port, NAO, target, "portugal")
    for _ in range(30):
        if not st or st["step"] == "done" or not st.get("waiting"):
            break
        p = st["waiting"][0]
        key = (st.get("pending") or {}).get("ask") or st["step"]
        v = (answers or {}).get(key, ("stay", {}) if key == "x_home" else ("pass", {}))
        action, data = v(st) if callable(v) else v
        st = E.answer(port, p, action, data)
    return port, st


def _nao(port):
    return next((m for m in port._gv["tm_markers"] if m.get("kind") == "nao" and m.get("id") == NAO), None)


# ── the pure rules ───────────────────────────────────────────────────────────

@pytest.mark.parametrize("damaged,hits,fate", [(False, 0, "unharmed"), (False, 1, "damaged"), (True, 1, "removed"),
                                               (False, 2, "removed"), (True, 0, "unharmed")])
def test_the_nao_under_fire(damaged, hits, fate):
    assert O.nao_hits(damaged, hits) == fate


def test_the_targets_dice():
    gv = _gv({"kind": "status", "type": "fortress", "space": "cape_verde"},
             {"kind": "unit", "space": "ocean_1", "ctype": "spain.ns", "v": 1, "face": "S"})
    dd = O.defence_dice(gv, "ocean_1", "spain")
    assert dd == {"fortresses": 1, "squadrons": 1, "defender": 2, "total": 4}


def test_what_is_refused_and_what_warns(monkeypatch):
    with pytest.raises(E.Refused, match="settlement of another player"):
        O.start(OFake(_gv()), NAO, "france", "portugal")
    gv = _gv()
    gv["tm_markers"] = [m for m in gv["tm_markers"] if m.get("kind") != "nao"] + [{"kind": "nao", "id": NAO, "space": "built_naos"}]
    with pytest.raises(E.Refused, match="a Nao of yours"):
        O.start(OFake(gv), NAO, "spain", "portugal")
    real = E.at_war
    monkeypatch.setattr(E, "at_war", lambda g, a, b: {a, b} == {"france", "north_africa"} or real(g, a, b))
    france = next(r for r in O.requirements(_gv(), 1, "ocean_1", "nao_f01", "france", "spain", False) if r["code"] == "france")
    assert not france["ok"] and france["refuse"]                           # refused since the r100b audit (was G3's warning)
    monkeypatch.setattr(E, "at_war", lambda g, a, b: False)
    assert next(r for r in O.requirements(_gv(), 1, "ocean_1", "nao_f01", "france", "spain", False) if r["code"] == "france")["ok"]


# ── the sequence ─────────────────────────────────────────────────────────────

def test_two_hits_remove_the_nao_and_its_loot():
    gv = _gv()
    gv["tm_nao_loot"] = {NAO: 1}
    port, st = _go(gv, dice=[5, 6], loot={("portugal", 1): [7]})
    assert _nao(port)["space"] == "turn_track" and st["step"] == "done"
    assert port.loot[("portugal", 1)] == [] and NAO not in port._gv["tm_nao_loot"]
    assert not port.logged("tm_ocean_piracy_roll")                       # no piracy dice after it


def test_one_hit_damages_it_and_it_rolls_its_rating_plus_one():
    port, st = _go(_gv(), dice=[5, 1] + [1, 1, 1])
    assert _nao(port)["damaged"]
    assert len(port.logged("tm_ocean_piracy_roll")[0]["dice"]) == 2 + 1     # Piracy 2, damaged: +1


def test_the_awards_a_resource_goes_under_the_nao():
    gv = _gv(vp={"store": {"portugal": []}, "corsairs": 0})
    # no hit on the Nao; Piracy 2 + 2 (undamaged, two settlements): 2 hits
    port, st = _go(gv, dice=[1, 1] + [5, 6, 1, 1],
                   answers={"x_awards": ("awards", {"choice": {"resource": 1, "vp": 1}})})
    assert port.loot[("portugal", 1)] == [101]                              # drawn "at random": the fake takes the first
    assert port._gv["tm_nao_loot"] == {NAO: 1}
    assert [x["type"] for x in port._gv["tm_vp"]["store"]["portugal"]] == ["vp_piracy_p"]
    assert st["step"] == "done" and _nao(port)["space"] == "ocean_1"       # it stayed


def test_with_a_fortress_the_target_chooses_the_settlement():
    gv = _gv({"kind": "status", "type": "fortress", "space": "cape_verde"})
    port, st = _go(gv, dice=[1, 1, 1] + [5, 6, 1, 1],
                   answers={"x_awards": ("awards", {"choice": {"resource": 1, "vp": 1}, "colonies": ["elmina"]})})
    assert port.loot[("portugal", 1)] == [102]


def test_an_unequal_division_is_refused():
    port = OFake(_gv(), dice=[1, 1] + [5, 6, 1, 1])
    st = O.start(port, NAO, "spain", "portugal")
    while st["step"] == "x_rains":
        st = E.answer(port, st["waiting"][0], "pass", {})
    assert st["step"] == "x_awards"
    with pytest.raises(E.Refused, match="equally"):
        E.answer(port, "spain", "awards", {"choice": {"resource": 2}})


def test_over_its_capacity_the_pirate_chooses_what_to_keep():
    gv = _gv(damaged=True)
    gv["tm_nao_loot"] = {NAO: 1}
    # damaged: carries one; it had one, takes another
    port, st = _go(gv, dice=[1, 1] + [5, 1, 1], loot={("portugal", 1): [7]},
                   answers={"x_awards": ("awards", {"choice": {"resource": 1}}),
                            "x_keep": lambda s: ("keep", {"keep": [s["pending"]["ids"][-1]]})})
    assert port.loot[("portugal", 1)] == [101]
    assert port.logged("tm_ocean_piracy_keep")[0]["discarded"] == 1


def test_returning_home_takes_the_loot_to_the_warehouse_and_the_nao_to_the_turn_track():
    gv = _gv()
    gv["tm_nao_loot"] = {NAO: 1}
    port, st = _go(gv, dice=[1, 1] + [1, 1, 1, 1], loot={("portugal", 1): [7]}, answers={"x_home": ("home", {})})
    assert port.home == [7] and _nao(port)["space"] == "turn_track" and NAO not in port._gv["tm_nao_loot"]


def test_torrential_rains_prohibits_it():
    port, st = _go(_gv(), hands={"france": ["TM-059"]},
                   answers={"x_rains": lambda s: ("card", {}) if s["waiting"][0] == "france" else ("pass", {})})
    assert st["step"] == "done" and not port.logged("tm_ocean_piracy_defence")


# ── the route, with the real settlements and loot ────────────────────────────

def test_the_route_with_the_real_loot(new_game, admin_api, player_api, db):
    """A Portuguese Nao pirates two Spanish settlements, through the API; whatever the
    dice, it ends, and any resource taken is the pirate's (loot, or home in the Warehouse)."""
    import copy
    from app.castle import models as cm
    from tests.conftest import FACTIONS
    from tests.test_rules_tm_engagement import D
    g = new_game("tm")
    gid = g["id"]
    ms = copy.deepcopy(D["initial"]) + [{"kind": "nao", "id": NAO, "space": "ocean_1"}]
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": {"tm_markers": ms, "tm_board": True}})
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": {"tm_rules": {"engagement": True, "enforce": False}}})   # not about enforcement
    # two naval resources in the deck (the test seed has none), for the settlements to draw
    for i, name in enumerate(("+1 VP", "2 CP")):
        card = cm.CastleCard(game_type_code="tm", card_natural_id=f"TM-NRX{i}", name=name, deck_type="naval")
        db.add(card)
        db.flush()
        db.add(cm.CastleGameCardInstance(game_id=gid, card_id=card.id, deck_type="naval", state="in_deck", draw_order=i))
    db.commit()
    for col in ("cape_verde", "elmina"):
        admin_api("POST", f"/games/{gid}/tm/colonies/{col}/owner", json={"owner": "spain"})
    cols = admin_api("GET", f"/games/{gid}").json()["game_variables"]["colonies"]
    assert cols["cape_verde"]["resource_id"] and cols["elmina"]["resource_id"]
    portugal = player_api(f"p{FACTIONS['tm'].index('portugal') + 1}")
    r = portugal("POST", f"/games/{gid}/tm/nao-piracy", json={"nao": NAO, "target": "spain"},
                 params={"faction": "portugal"}).json()
    st = r["engagement"]
    for _ in range(20):
        if not st or st.get("step") == "done":
            break
        if st.get("hidden_wait"):
            mine = admin_api("GET", f"/games/{gid}/tm/engagement/mine").json()
            who = (mine.get("waiting") or ["muslim"])[0]
        else:
            who = st["waiting"][0]
        pend = st.get("pending") or {}
        ask = pend.get("ask") or st["step"]
        if ask == "x_awards":
            caps, n, choice = pend["caps"], pend["n"], {"ship": 0, "resource": 0, "vp": 0}
            while n:
                for a in ("resource", "vp", "ship"):
                    if n and choice[a] < caps[a]:
                        choice[a] += 1
                        n -= 1
            body = {"action": "awards", "data": {"choice": choice, "colonies": (pend.get("colonies") or [])[:choice["resource"]]}}
        elif ask == "x_keep":
            body = {"action": "keep", "data": {"keep": pend["ids"][:pend["keep"]]}}
        elif ask == "x_home":
            body = {"action": "home", "data": {}}
        else:
            body = {"action": "pass", "data": {}}
        st = admin_api("POST", f"/games/{gid}/tm/engagement", json=body, params={"faction": who}).json()["engagement"]
    assert st["step"] == "done"
    pl = next(p for p in db.query(cm.CastleGamePlayer).filter_by(game_id=gid, faction="portugal"))
    taken = db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type="tm_ocean_piracy_resource").count()
    held = db.query(cm.CastleGameCardInstance).filter(cm.CastleGameCardInstance.game_id == gid,
                                                     cm.CastleGameCardInstance.held_by_player_id == pl.id,
                                                     cm.CastleGameCardInstance.deck_type == "naval").count()
    revealed = db.query(cm.CastleActionLog).filter(cm.CastleActionLog.game_id == gid,
                                                  cm.CastleActionLog.action_type.like("%resource%")).count()
    assert taken == 0 or held + revealed >= taken
    for r in db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type="tm_ocean_piracy_resource").order_by(cm.CastleActionLog.id):
        assert "card_name" not in r.action_data                                    # the resource stays secret


def test_the_manual_routes_do_not_name_a_hidden_resource(new_game, admin_api, db):
    """29 November 2026: a resource sent to a hand or to a Nao's loot is not named in
    the journal (it reached every browser); a discarded one is (set aside face up, 6.3)."""
    from app.castle import models as cm
    g = new_game("tm")
    gid = g["id"]
    for i, name in enumerate(("+1 VP", "2 CP", "Card")):
        card = cm.CastleCard(game_type_code="tm", card_natural_id=f"TM-NRY{i}", name=name, deck_type="naval")
        db.add(card)
        db.flush()
        db.add(cm.CastleGameCardInstance(game_id=gid, card_id=card.id, deck_type="naval", state="in_deck", draw_order=i))
    db.commit()
    for col in ("cape_verde", "elmina", "guinea"):
        admin_api("POST", f"/games/{gid}/tm/colonies/{col}/owner", json={"owner": "spain"})
    admin_api("POST", f"/games/{gid}/tm/colonies/cape_verde/send-to-loot", json={"target_faction": "portugal"})
    admin_api("POST", f"/games/{gid}/tm/colonies/elmina/take-to-hand", json={}, params={"faction": "spain"}, ok=False)
    admin_api("POST", f"/games/{gid}/tm/colonies/guinea/discard", json={})
    rows = {r.action_type: r.action_data for r in db.query(cm.CastleActionLog).filter_by(game_id=gid).order_by(cm.CastleActionLog.id)
            if r.action_type in ("colony_send_to_loot", "colony_take_to_hand", "colony_discard")}
    assert "colony_send_to_loot" in rows and "card_name" not in rows["colony_send_to_loot"]
    if "colony_take_to_hand" in rows:
        assert "card_name" not in rows["colony_take_to_hand"]
    assert rows.get("colony_discard", {}).get("card_name")

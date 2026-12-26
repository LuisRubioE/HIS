"""What an event allows for the rest of its impulse (games/tm/impulses.py grants): free
naval moves (TM-003, TM-011, TM-067, TM-092), CP only for naval actions (TM-012, TM-033),
piracy with no marker, a Nao straight into a settlement and +1 on the Cartography table (Sea Dog)."""
import copy

from app.castle.games.tm import actions as A
from app.castle.games.tm import events as EV
from app.castle.games.tm import exploration as X
from app.castle.games.tm import impulses as IMP
from app.castle.games.tm import set_aside as SA
from tests.test_rules_tm_engagement import D, _board
from tests.test_rules_tm_events import FakeHands


def _imp(player, kind="event", cp=0):
    return {"turn": 1, "n": 1, "current": "spain", "passes": 0,
            "log": [{"n": 1, "player": player, "kind": kind, "card": "x", "cp": cp, "out_of_order": False}]}


def _gv(player, **kw):
    gv = _board()
    gv["tm_markers"] = copy.deepcopy(D["initial"])
    gv["tm_vp"] = {"store": {p: [] for p in EV.PLAYERS}, "flags": {}, "forts": {p: 2 for p in EV.PLAYERS}}
    gv["tm_impulse"] = _imp(player, **kw)
    return gv


def _row(m, key):
    return next(r for r in m["actions"] if r["key"] == key)


def test_free_naval_moves_cost_nothing_until_used_up():
    st = IMP.grant(_imp("portugal", "ops", 3), 1, "portugal", "Overseas Kingdom", naval_move=2)
    assert IMP.grant(_imp("portugal"), 1, "spain", "x", naval_move=1) is None            # not his impulse
    assert IMP.cost_now(st, 1, "portugal", "naval_move") == 0
    st, e, w = IMP.spend(st, 1, "portugal", "naval_move", cp=0, auto=True)
    assert e["free"] and not w and IMP.grants_of(st, 1, "portugal")["naval_move"] == 1
    st, e, w = IMP.spend(st, 1, "portugal", "naval_move", cp=0, auto=True)
    assert IMP.cost_now(st, 1, "portugal", "naval_move") == 1                             # the third one is paid


def test_the_menu_offers_the_free_naval_move_and_holds_back_the_rest_with_reserved_cp():
    gv = _gv("muslim", cp=8)
    SA.release(gv["tm_markers"], "turn4")          # the Berber Home card comes at Turn 4, with its squadron (Scenario Book)
    gv["tm_impulse"] = IMP.grant(gv["tm_impulse"], 1, "muslim", "Barbary Pirates of Tlemcen",
                                 only=list(IMP.NAVAL_ONLY), only_label="Barbary Pirates of Tlemcen", piracy_no_markers=True)
    m = A.menu(gv, 1, "muslim")
    assert _row(m, "naval_move")["server"] and _row(m, "naval_move")["choices"]
    assert not _row(m, "corsair")["why_not"] and "only for naval actions" in _row(m, "regular")["why_not"]
    assert "only for naval actions" in _row(m, "move_clear")["why_not"]
    assert any("no marker" in n for n in m["grants"])
    st, _e, w = IMP.spend(gv["tm_impulse"], 1, "muslim", "regular", cp=2)
    assert any("only for" in x for x in w)


def test_overseas_kingdom_gives_two_free_naval_moves():
    gv = _gv("portugal")
    port = FakeHands(gv)
    p = EV.on_play(port, "TM-003", "TM-003", "portugal")
    p = EV.answer(port, "portugal", {"option": ["a"]})
    ans = {f["key"]: [f["options"][0]["value"]] for f in p["form"]["fields"]}
    EV.answer(port, "portugal", ans)
    assert IMP.grants_of(port._gv["tm_impulse"], 1, "portugal")["naval_move"] == 2
    row = _row(A.menu(port._gv, 1, "portugal"), "naval_move")
    assert row["cost"] == 0 and row["free"] == 2


def test_sea_dog_naval_moves_a_nao_into_a_settlement_and_plus_one_on_terra_incognita():
    gv = _gv("portugal")
    gv["colonies"] = {"cape_verde": {"owner": "portugal"}}
    port = FakeHands(gv)
    EV.on_play(port, "TM-092", "TM-092", "portugal")
    g = IMP.grants_of(port._gv["tm_impulse"], 1, "portugal")
    assert g["naval_move"] == 2 and g["nao_settlement"] and g["mapping"] == 1
    port._gv["tm_impulse"]["turn"] = 3                                     # Naos are built from Turn 3
    vals = [o["value"] for o in A.choices(port._gv, 3, "portugal", "nao")]
    assert "built_naos" in vals and "cape_verde" in vals
    gv2, rep = A.execute(port._gv, 3, "portugal", "nao", "cape_verde")
    assert any(m.get("kind") == "nao" and m.get("space") == "cape_verde" for m in gv2["tm_markers"])
    assert "cape_verde" not in [o["value"] for o in A.choices(gv2, 3, "portugal", "nao")]   # one Nao a settlement


def test_the_mapping_bonus_is_for_the_cartography_table_not_terra_incognita():
    """16.6 lists Sea Dog among the Cartography modifiers only (the card: "+1 on the Mapping table")."""
    gv = {"tm_board": True, "tm_markers": copy.deepcopy(D["initial"]) + [{"kind": "nao", "id": "nao_p11", "space": "ocean_1"}]}
    dice = iter([4, 4, 4, 4])
    _g, _l, rep = X.voyage(gv, 3, "portugal", "ocean_1", "ocean_2", [{"item": {"kind": "nao", "id": "nao_p11"}}],
                           lambda why: [next(dice), next(dice)], {"mapping": 1})
    assert rep["terra"]["mods"] == 0
    gv["tm_markers"].append({"kind": "control", "space": "ocean_1", "power": "portugal", "shape": "hex"})
    _g, rep = X.cartography_roll(gv, "portugal", "ocean_1", None, lambda why: [4, 4], {"mapping": 1})
    assert rep["mods"] == 1


def test_algiers_regency_reserves_its_cp_for_naval_moves_and_piracy():
    gv = _gv("muslim")
    port = FakeHands(gv)
    EV.on_play(port, "TM-033", "TM-033", "muslim")
    g = IMP.grants_of(port._gv["tm_impulse"], 1, "muslim")
    assert g["naval_keep"] == 6 and g["keep_for"] == ["naval_move", "piracy"] and g["piracy_no_markers"] and not g.get("only")


def test_the_route_spends_nothing_for_a_free_naval_move(new_game, admin_api, db, monkeypatch):
    from app.castle import deck_engine as de, models as cm
    g = new_game("tm")
    game = db.get(cm.CastleGame, g["id"])
    gv = dict(game.game_variables or {}, **_gv("spain", kind="ops", cp=2))
    gv["tm_impulse"] = IMP.grant(gv["tm_impulse"], 1, "spain", "x", naval_move=1)
    de._tm_save_gv(db, game, gv)
    db.commit()
    monkeypatch.setattr(de, "_tm_in_action_phase", lambda *a, **k: True)
    m = admin_api("POST", f"/games/{g['id']}/tm/actions", params={"faction": "spain"}, json={"action": "naval_move", "choice": "spain"}).json()
    assert m["budget"]["left"] == 2 and _row(m, "naval_move")["cost"] == 1
    m = admin_api("POST", f"/games/{g['id']}/tm/actions", params={"faction": "spain"}, json={"action": "naval_move", "choice": "spain"}).json()
    assert m["budget"]["left"] == 1

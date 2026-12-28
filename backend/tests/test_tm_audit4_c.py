"""TM: the fourth audit of December 2026, the war on land: a beaten garrison of two owners (14.1), the
units lost beyond a loss for want of counters (5.3), Mercenary Militias (TM-061), the relief force (15.2),
the Guanches' captives (21.8), sieges of an independent key and the immediate assaults (TM-052, TM-055)."""
import copy

import pytest

from app.castle import deck_engine as de, models as cm
from app.castle.games.tm import battle as B
from app.castle.games.tm import engagement as E
from app.castle.games.tm import impulses as IMP
from app.castle.games.tm import sieges as SG
from tests.test_tm_audit2_f import card, dice
from tests.test_tm_audit3_a import CAV, LEAD, MIL, R, T
from tests.test_tm_audit3_c import FULL, D, inf
from tests.test_tm_audit_move import _gv, _lead, _status, _u

M = lambda p, n=1: R(p, n, "inf|M")
OK = lambda r: (r.status_code, r.text) if r.status_code != 200 else None


@pytest.fixture
def tab(new_game, admin_api, player_api, db):
    return lambda gv, **kw: T(new_game, admin_api, player_api, db, gv, **kw)


def give(t, who, nid, name, kind="response"):
    for i in t.db.query(cm.CastleGameCardInstance).filter_by(game_id=t.gid):
        if i.card.card_natural_id == nid:
            t.db.delete(i)
    t.db.commit()
    card(t, nid, name, holder=who, card_type=kind)


def on_to(t, *stop, **answers):
    """The sequence on, each question answered in the simplest way (or as answers says), to one of these steps."""
    for _ in range(80):
        st = t.st
        if not st or st["step"] in stop:
            return st
        r = t.answer()
        assert not OK(r), (st["step"], OK(r))
    raise AssertionError("no end")


def tight(gv, power, *keep):
    """The board with every small counter of the power in use: its other stacks cannot be changed (5.3)."""
    full = dict(FULL, portugal=(10, 4), france=(12, 6), aragon=(8, 4), north_africa=(12, 6))
    n1, n2 = [n - sum(1 for m in gv["tm_markers"] if m.get("ctype") == f"{power}.inf.{v}") for v, n in zip((1, 2), full[power])]
    home = [s for s in sorted(D["spaces"]) if s not in keep and D["spaces"][s].get("home") == power]
    spaces = list(dict.fromkeys(home + [s for s in sorted(D["spaces"]) if s not in keep]))
    gv["tm_markers"] += [m for s in spaces[:n1] for m in inf(s, power, 1)] + [m for s in spaces[n1:n1 + n2] for m in inf(s, power, 2)]
    return gv


# ── CORC-1, CORC-A1: a beaten garrison of two owners, and a space open to the first alone (14.1) ─────────────

def _two_owners(tab, monkeypatch, portugal, castile, *more):
    dice(monkeypatch, then=3)
    gv = _gv(_u("granada", "portugal", portugal), _u("granada", "castile", castile), *more, _u("alhama", "nasrid", 10), _lead("alhama", "muley_hacen"),
             ctrl={"granada": "portugal", "almeria": "france", "guadix": "nasrid", "loja": "nasrid", "alhama": "nasrid"},
             war=[("nasrid", "spain"), ("nasrid", "portugal")], allied=[("portugal", "spain"), ("portugal", "france")])
    t = tab(gv, who="muslim")
    assert not OK(t.move("muslim", "alhama", "granada", R("nasrid", 8), LEAD("muley_hacen")))
    dice(monkeypatch, 6, 6, 6, then=3)
    on_to(t, "b_retreat_ask")
    return t


@pytest.mark.parametrize("inside", [0, 3])
def test_corc1_the_second_owner_names_the_only_space_though_it_is_closed_to_them(tab, monkeypatch, inside):
    t = _two_owners(tab, monkeypatch, 4, 6)
    assert not OK(t.post("portugal", "/tm/engagement", action="retreat", data={"to": "almeria", "inside": [R("portugal", 1)], "leaders": []}))
    p = t.st["pending"]
    assert t.st["waiting"] == ["spain"] and p["destinations"] == ["almeria"] and p["shut"] == {"almeria": ["castile"]} and p["inside_max"] == 3
    had = next(x["n"] for x in p["avail"] if x.get("cls"))
    assert had > 3                                    # not all of them fit inside
    r = t.post("spain", "/tm/engagement", action="retreat", data={"to": "almeria", "inside": [R("castile", inside)] if inside else [], "leaders": []})
    assert not OK(r) and (t.st or {}).get("step") != "b_retreat_ask"
    assert t.units("almeria", "portugal") >= 1 and not t.units("almeria", "castile")
    assert t.units("granada", "castile") == inside and t.units("granada", "portugal") == 1      # the others are eliminated
    assert "Castile" in t.log("tm_battle_retreat")[-1]["shut_out"]


def test_corc1_a_space_open_to_part_of_them_is_still_asked_for(tab, monkeypatch):
    """The refusal stays where there is another space to choose."""
    near = E.neighbours("alhama")
    gv = _gv(_u("alhama", "nasrid", 3), _u("alhama", "north_africa", 3), _u("alhama", "castile", 7),
             ctrl={**{s: "castile" for s in near}, "loja": "nasrid"}, war=[("spain", "nasrid")], allied=[("spain", "north_africa")], muley_hacen_zahara=True)
    from tests.test_tm_rulings_1227_r1 import _lost
    port, st = _lost(gv, "alhama", ["nasrid", "north_africa"])
    other = next(s for s in st["pending"]["destinations"] if s != "loja")
    with pytest.raises(E.Refused, match="closed to the units"):
        B.answer(port, copy.deepcopy(st), "muslim", "retreat", {"to": other, "inside": []})


def test_corca1_with_no_place_left_the_last_owner_is_told_the_space_is_closed(tab, monkeypatch):
    t = _two_owners(tab, monkeypatch, 8, 4, _lead("granada", "ferdinand"))
    assert not OK(t.post("portugal", "/tm/engagement", action="retreat", data={"to": "almeria", "inside": [R("portugal", 4)], "leaders": []}))
    p = t.st["pending"]
    assert t.st["waiting"] == ["spain"] and p["inside_max"] == 0 and p["leaders_in"] and p["destinations"] == ["almeria"]
    assert p["shut"] == {"almeria": ["castile"]}
    assert not OK(t.post("spain", "/tm/engagement", action="retreat", data={"to": "almeria", "inside": [], "leaders": ["ferdinand"]}))
    assert next(m["space"] for m in t.gv["tm_markers"] if m.get("id") == "ferdinand") == "granada" and not t.units("granada", "castile")


# ── CORC-3, CORD-5, CORE-15: the units lost beyond a loss for want of counters are told (5.3) ────────────────

MORE = "the counters left could not show the rest (5.3)"


def _loja(tab, monkeypatch, *cards, nasrid=(4,)):
    dice(monkeypatch, then=3)
    gv = _gv(inf("loja", "nasrid", *nasrid, face="M"), inf("loja", "nasrid", 4), inf("cordoba", "castile", 4),
             ctrl={"loja": "nasrid", "cordoba": "castile"}, war=[("nasrid", "spain")])
    t = tab(tight(gv, "nasrid", "loja", "cordoba", "baza"), who="spain")
    for nid, name in cards:
        give(t, "spain", nid, name)
    assert not OK(t.move("spain", "cordoba", "loja", R("castile", 4)))
    on_to(t, "b_resp")
    return t


def test_corc3_nobles_return_home_in_a_battle(tab, monkeypatch):
    t = _loja(tab, monkeypatch, ("TM-053", "Nobles Return Home"))
    r = t.post("spain", "/tm/engagement", action="card", data={"nid": "TM-053", "remove": [{"space": "loja", "cls": "nasrid|inf|M", "n": 2}]})
    assert not OK(r)
    said = next(x["effect"] for x in t.log("tm_engage_card") if x["card"] == "Nobles Return Home")
    assert said == f"2 Nasrids militia in Loja sent home; 2 more Nasrids militia lost in Loja: {MORE}"


def test_corc3_militia_won_over_by_mercenary_militias(tab, monkeypatch):
    t = _loja(tab, monkeypatch, ("TM-061", "Mercenary Militias"))
    r = t.post("spain", "/tm/engagement", action="card", data={"nid": "TM-061", "option": "switch",
               "remove": [{"space": "loja", "cls": "nasrid|inf|M", "n": 1}], "add": [{"space": "loja", "power": "castile", "n": 1}]})
    assert not OK(r)
    said = next(x["effect"] for x in t.log("tm_engage_card") if x["card"] == "Mercenary Militias")
    assert said == f"1 Nasrids militia in Loja won over; 3 more Nasrids militia lost in Loja: {MORE}; 1 Castile militia added in Loja"


def test_corc3_nobles_return_home_in_an_assault(tab, monkeypatch):
    dice(monkeypatch, then=3)
    gv = _gv(inf("alhama", "nasrid", 4, face="M"), inf("alhama", "castile", 4, 2), ctrl={"alhama": "nasrid"}, war=[("nasrid", "spain")])
    gv = SG.record(tight(gv, "nasrid", "alhama"), "alhama", "spain", ["castile"], "muslim", ["nasrid"], 4, 0)
    t = tab(gv, who="spain")
    give(t, "spain", "TM-053", "Nobles Return Home")
    assert not OK(t.post("spain", "/tm/assault", space="alhama", picks=[R("castile", 4)]))
    on_to(t, "a_resp")
    assert not OK(t.post("spain", "/tm/engagement", action="card", data={"nid": "TM-053", "remove": [{"space": "alhama", "cls": "nasrid|inf|M", "n": 2}]}))
    said = next(x["effect"] for x in t.log("tm_engage_card") if x["card"] == "Nobles Return Home")
    assert "2 Nasrids militia in Alhama sent home; 2 more" in said and MORE in said


def _winter_item(t, kind, player):
    return next(i for i in de.tm_resources_items(t.game) if i["kind"] == kind and i["player"] == player)


def test_corc3_militia_that_disband_in_the_winter(tab, monkeypatch):
    gv = _gv(inf("cordoba", "castile", 4, face="M"), ctrl={"cordoba": "castile"})
    t = tab(tight(gv, "castile", "cordoba"))
    dice(monkeypatch, 1, then=6)
    r = de.tm_resources_roll(t.db, t.game, _winter_item(t, "disband", "spain")["key"], {}, 1, "x")
    t.db.commit()
    assert r["lost"] == 1 and not t.units("cordoba", "castile")
    assert r["extra"] == t.log("tm_militia_disband")[-1]["extra"] == [f"3 more Castile militia lost in Córdoba: {MORE}"]


def test_cord5_the_militia_question_says_where_they_cost_more(tab, monkeypatch):
    gv = _gv(inf("sagres", "portugal", 4, face="M"), ctrl={"sagres": "portugal", "faro": "portugal"})
    gv = tight(gv, "portugal", "sagres")
    for m in gv["tm_markers"]:                         # one of the counters in use is a militia that may disband too
        if m.get("ctype") == "portugal.inf.1" and m.get("space") not in ("sagres",):
            m.update(space="faro", face="M")
            break
    t = tab(gv)
    dice(monkeypatch, 1, then=6)
    key = _winter_item(t, "disband", "portugal")["key"]
    r = de.tm_resources_roll(t.db, t.game, key, {}, 1, "x")
    t.db.commit()
    assert r["dear"] == {"sagres": {"1": 3}}
    assert "dear" not in t.log("tm_militia_disband")[-1]
    done = de.tm_resources_assign(t.db, t.game, key, {"sagres": 1}, 1, "x")
    t.db.commit()
    assert done["extra"] == [f"3 more Portugal militia lost in Sagres: {MORE}"] and "dear" not in done


def test_cord5_the_winter_plague_says_the_units_lost_beyond_its_dice(tab, monkeypatch):
    gv = _gv(inf("sagres", "portugal", 4), _status("sagres", "plague"), ctrl={"sagres": "portugal"})
    t = tab(tight(gv, "portugal", "sagres"))
    dice(monkeypatch, 1, then=6)
    r = de.tm_resources_roll(t.db, t.game, _winter_item(t, "plague", "portugal")["key"], {}, 1, "x")
    t.db.commit()
    assert not t.units("sagres", "portugal") and r["spaces"]["sagres"]["extra"] == f"and 3 more Portugal regulars: {MORE}"


def test_cord5_the_choice_of_the_plagues_losses_is_warned_and_told(tab, monkeypatch):
    gv = _gv(inf("sagres", "portugal", 4), inf("sagres", "portugal", 4, face="M"), _status("sagres", "plague"), ctrl={"sagres": "portugal"})
    t = tab(tight(gv, "portugal", "sagres"))
    dice(monkeypatch, 1, then=6)
    key = _winter_item(t, "plague", "portugal")["key"]
    r = de.tm_resources_roll(t.db, t.game, key, {}, 1, "x")
    t.db.commit()
    R_, M_ = "portugal|inf|R", "portugal|inf|M"
    pend = de._tm_res_state(t.gv, 4)["pending"][key]
    assert {"lost": {M_: 1}, "extra": [{"cls": M_, "n": 3}]} in pend["dear"]["sagres"] and r["manual"] == {"sagres": 1}
    done = de.tm_resources_assign(t.db, t.game, key, {"sagres": {R_: 1}}, 1, "x")
    t.db.commit()
    assert done["spaces"]["sagres"]["extra"] == f"and 3 more Portugal regulars: {MORE}"
    assert MORE in t.log("tm_plague_removed")[-1]["manual"]["Sagres"]


def test_core15_famine_warns_and_tells_and_takes_no_unit_more_than_needed(tab, monkeypatch):
    # 6 regulars (4, 2) and 5 militia (4, 1): a regular and a militia less can be shown (4, 1 and 4) by one step
    gv = _gv(inf("zaragoza", "aragon", 4, 2), inf("zaragoza", "aragon", 4, 1, face="M"), inf("cordoba", "castile", 4), inf("cordoba", "castile", 4, face="M"), ctrl={"zaragoza": "aragon", "cordoba": "castile"})
    t = tab(tight(tight(gv, "aragon", "zaragoza"), "castile", "cordoba"), who=None)
    give(t, "muslim", "TM-076", "Famine", "event")
    assert not OK(t.play("muslim", "TM-076"))
    fields = t.gv["tm_event"]["form"]["fields"]
    z = next(f for f in fields if any(o["value"].startswith("zaragoza|") for o in f["options"]))
    c = next(f for f in fields if any(o["value"].startswith("cordoba|") for o in f["options"]))
    A_, C_ = "aragon|inf|", "castile|inf|R"
    assert {"lost": {C_: 2}, "extra": [{"cls": C_, "n": 2}], "space": "cordoba"} in c["dear"]
    assert not [x for x in z.get("dear") or [] if x["lost"] == {A_ + "R": 1, A_ + "M": 1}]
    ans = {f["key"]: [o["value"] for o in f["options"]][:f["min"]] for f in fields}
    ans[z["key"]] = [f"zaragoza|{A_}R|1", f"zaragoza|{A_}M|1"]
    assert not OK(t.post("muslim", "/tm/event", answers=ans))
    assert t.units("zaragoza", "aragon") == 9 and t.units("cordoba", "castile") == 4
    said = t.log("tm_event")[-1]["units"]
    assert "2 Castile militia in Córdoba lost" in said and f"2 more Castile militia lost in Córdoba: {MORE}" in said


# ── CORC-2: who leaves a space with the Plague when the counters cannot show the rest (13.1, 5.3) ────────────

def _ill(tab, *units, to="loja", **kw):
    gv = _gv(*units, _lead("cordoba", "ferdinand"), inf("loja", "nasrid", 1), _status("cordoba", "plague"),
             ctrl={"loja": "nasrid", "cordoba": "castile", "seville": "castile"}, war=[("nasrid", "spain")])
    return tab(tight(gv, "castile", "loja", "cordoba", "seville"), **kw)


def test_corc2_the_dice_stand_when_the_counters_take_everyone(tab, monkeypatch):
    t = _ill(tab, inf("cordoba", "castile", 4, face="M"))
    dice(monkeypatch, 1, then=6)
    r = t.move("spain", "cordoba", "seville", M("castile", 4), LEAD("ferdinand"))
    assert not OK(r) and not t.units("cordoba", "castile")
    lost = t.log("tm_plague_losses")[-1]
    assert lost["extra"] == f"and 3 more Castile militia: {MORE}"
    assert next(m["space"] for m in t.gv["tm_markers"] if m.get("id") == "ferdinand") == "seville" and t.spent() == 1      # he goes on alone


def test_corc2_a_leader_left_alone_does_not_undo_the_dice(tab, monkeypatch):
    t = _ill(tab, inf("cordoba", "castile", 4, face="M"))
    dice(monkeypatch, 1, then=6)
    r = t.move("spain", "cordoba", "loja", M("castile", 4), LEAD("ferdinand"))
    assert not OK(r) and not t.units("cordoba", "castile") and t.spent() >= 1


def test_corc2_the_losses_chosen_take_more_and_the_others_move(tab, monkeypatch):
    t = _ill(tab, inf("cordoba", "castile", 4, face="M"), inf("cordoba", "castile", 4))
    dice(monkeypatch, 1, then=6)
    assert not OK(t.move("spain", "cordoba", "loja", M("castile", 4), R("castile", 4), LEAD("ferdinand")))
    pend = t.gv["tm_plague"]
    assert {"lost": {"castile|inf|M": 1}, "extra": [{"cls": "castile|inf|M", "n": 3}]} in pend["dear"]
    assert not OK(t.post("spain", "/tm/plague", losses=[M("castile", 1)]))
    assert t.units("cordoba", "castile") == 0 and t.units("loja", "castile") == 4 and t.spent() == 1
    assert not t.log("tm_plague_move_void") and MORE in t.log("tm_plague_losses")[-1]["extra"]


def test_corc2_interceptors_out_of_the_plague(tab, monkeypatch):
    gv = _gv(inf("cordoba", "castile", 4, face="M"), inf("granada", "nasrid", 1, 1, 1), _status("cordoba", "plague"), _lead("cordoba", "ferdinand"),
             ctrl={"granada": "nasrid", "loja": "nasrid", "cordoba": "castile"}, war=[("nasrid", "spain")])
    t = tab(tight(gv, "castile", "loja", "cordoba", "granada"), who="muslim")
    assert not OK(t.move("muslim", "granada", "loja", R("nasrid", 3)))
    st = on_to(t, "intercept")
    dice(monkeypatch, 6, 6, 1, then=6)
    assert not OK(t.post("spain", "/tm/engagement", action="intercept", data={"picks": st["pending"]["avail"]}))
    assert not t.units("cordoba", "castile") and MORE in t.log("tm_plague_losses")[-1]["extra"]
    on_to(t)
    assert t.units("loja", "nasrid") == 3


# ── CORC-A2, CORC-4, CORC-5: Mercenary Militias (TM-061) ─────────────────────────────────────────────────────

OTTOMANS = lambda sid: [{"kind": "unit", "space": sid, "ctype": "ottoman.reg.1", "v": 1} for _ in range(3)]


def _merc_options(t, who):
    give(t, who, "TM-061", "Mercenary Militias")
    assert not OK(t.post(who, f"/cards/{t.inst('TM-061').id}/play", play_type="event", tm_as="impulse"))
    return [o["value"] for o in t.gv["tm_event"]["form"]["fields"][0]["options"]]


def test_corca2_the_militia_of_castile_or_aragon_where_spain_controls(tab):
    t = tab(_gv(ctrl={"loja": "spain", "baza": "spain"}), who=None)
    from app.castle.games.tm import events as EV
    opts = EV._merc_spaces(t.gv, 4, "spain")
    assert {("loja", "castile"), ("loja", "aragon")} <= set(opts) and not [x for x in opts if x[1] == "spain"]
    assert len(opts) == len(set(opts))


def test_corc4_north_african_militia_where_the_ottomans_are(tab):
    t = tab(_gv(OTTOMANS("tetouan"), ctrl={"tetouan": "portugal"}), who=None)
    opts = _merc_options(t, "muslim")
    assert "tetouan|north_africa" in opts and not [x for x in opts if x.endswith("|ottoman")]
    assert not OK(t.post("muslim", "/tm/event", answers={"where": ["tetouan|north_africa"]}))
    assert t.units("tetouan", "north_africa") == 4


def test_corc4_the_ottomans_who_attack_are_joined_by_north_africans(tab, monkeypatch):
    dice(monkeypatch, then=3)
    t = tab(_gv(OTTOMANS("tetouan"), inf("chefchaouen", "portugal", 2), ctrl={"tetouan": "portugal", "chefchaouen": "portugal"},
                war=[("ottoman", "portugal"), ("north_africa", "portugal")]), who="muslim")
    give(t, "muslim", "TM-061", "Mercenary Militias")
    assert not OK(t.move("muslim", "tetouan", "chefchaouen", {"cls": "ottoman|reg|", "n": 3}))
    st = on_to(t, "b_resp")
    r = t.post("muslim", "/tm/engagement", action="card", data={"nid": "TM-061", "option": "add", "add": [{"space": "chefchaouen", "power": "north_africa", "n": 4}]})
    assert not OK(r) and t.units("chefchaouen", "north_africa") == 4 and st["to"] == "chefchaouen"
    assert "north_africa" in t.st["battle"]["att"]["powers"]


def test_corca2_in_a_battles_window(tab, monkeypatch):
    t = _loja(tab, monkeypatch, ("TM-061", "Mercenary Militias"))
    t.put(tm_markers=t.gv["tm_markers"] + [{"kind": "control", "space": "baza", "power": "spain"}])
    r = t.post("spain", "/tm/engagement", action="card", data={"nid": "TM-061", "option": "add", "add": [{"space": "baza", "power": "aragon", "n": 4}]})
    assert not OK(r) and t.units("baza", "aragon") == 4


def test_corc5_those_who_change_sides_keep_to_the_limit_of_a_foreign_war(tab):
    box = "war_brittany"
    bretons = [{"kind": "unit", "space": box, "ctype": "independent.reg.2-1", "v": 1, "face": "R"} for _ in range(3)]
    t = tab(_gv(inf(box, "france", 4, 2), inf(box, "castile", 2, 1, face="M"), bretons, ctrl={}, war=[("france", "spain")]), who="france")
    give(t, "france", "TM-061", "Mercenary Militias")
    assert not OK(t.post("france", "/tm/foreign-war", box=box))
    say = lambda n: t.post("france", "/tm/engagement", action="card", data={"nid": "TM-061", "option": "switch",
                           "remove": [{"space": box, "cls": "castile|inf|M", "n": n}], "add": [{"space": box, "power": "france", "n": n}]})
    r = say(3)
    assert r.status_code == 400 and "only 2 more units of that power fit" in r.text
    assert not OK(say(2)) and t.units(box, "france") == 8


# ── RBB-2: a beaten relief force: its player shares out the losses between besieged and relief (15.2) ────────

def _relieved(tab, monkeypatch, garrison, relief, *throw):
    gv = _gv(_u("malaga", "nasrid", garrison), _u("malaga", "castile", 5), _u("alhama", "nasrid", relief), _lead("alhama", "el_zagal"),
             ctrl={"malaga": "nasrid", "alhama": "nasrid"}, war=[("nasrid", "spain")])
    t = tab(SG.record(gv, "malaga", "spain", ["castile"], "muslim", ["nasrid"], 4, 0), who="muslim")
    dice(monkeypatch, then=1)
    assert not OK(t.move("muslim", "alhama", "malaga", R("nasrid", relief), LEAD("el_zagal")))
    on_to(t, "b_relief_ask")
    assert not OK(t.post("muslim", "/tm/engagement", action="relief", data={"picks": t.st["pending"]["avail"]}))
    on_to(t, "b_cdef")
    dice(monkeypatch, *throw, then=1)
    on_to(t, "b_retreat_ask")
    return t


EL_ZAGAL = lambda t: next(m["space"] for m in t.gv["tm_markers"] if m.get("id") == "el_zagal")


@pytest.mark.parametrize("inside,left,leader", [(0, 2, "alhama"), (1, 1, "alhama"), (2, 0, "dungeon.spain")])
def test_rbb2_who_of_a_beaten_relief_force_died(tab, monkeypatch, inside, left, leader):
    # four Nasrids and El Zagal roll first (all miss); Castile hits twice
    t = _relieved(tab, monkeypatch, 2, 2, *([1] * (4 + D["leaders"]["el_zagal"]["battle"])), 6, 6)
    p = t.st["pending"]
    assert p["split"] == {"nasrid|inf|R": [0, 2]} and p["destinations"] == ["alhama"] and t.st["waiting"] == ["muslim"]
    assert not OK(t.post("muslim", "/tm/engagement", action="retreat", data={"to": "alhama", "inside": [R("nasrid", inside)] if inside else []}))
    assert (t.units("malaga", "nasrid"), t.units("alhama", "nasrid"), EL_ZAGAL(t)) == (inside, left, leader)


def test_rbb2_no_more_dead_than_each_part_had(tab, monkeypatch):
    t = _relieved(tab, monkeypatch, 3, 1, *([1] * (4 + D["leaders"]["el_zagal"]["battle"])), 6, 6)
    assert t.st["pending"]["split"] == {"nasrid|inf|R": [1, 2]}      # the relief force had one: one of the dead at least was inside
    for n in (0, 3):
        r = t.post("muslim", "/tm/engagement", action="retreat", data={"to": "alhama", "inside": [R("nasrid", n)] if n else []})
        assert r.status_code == 400
    assert not OK(t.post("muslim", "/tm/engagement", action="retreat", data={"to": "alhama", "inside": [R("nasrid", 1)]}))
    assert (t.units("malaga", "nasrid"), t.units("alhama", "nasrid"), EL_ZAGAL(t)) == (1, 1, "alhama")


# ── RBB-1: the Guanches take no prisoners, whoever moves them (21.8, 14 step 9) ──────────────────────────────

GUANCHES = lambda sid, n: [{"kind": "unit", "space": sid, "ctype": "guanche.reg.1", "v": 1} for _ in range(n)]
WHERE = lambda t, lid: next((m["space"] for m in t.gv["tm_markers"] if m.get("id") == lid), None)
CAUGHT = lambda t: [x for v in ((t.gv.get("tm_vp") or {}).get("store") or {}).values() for x in v if x.get("label") == "First leader captured"]


@pytest.mark.parametrize("escort", [0, 1])
def test_rbb1_a_leader_the_guanches_find_alone_goes_to_the_turn_track(tab, monkeypatch, escort):
    dice(monkeypatch, then=1)
    gv = _gv(GUANCHES("telde", 3), _lead("real_de_las_palmas", "isabella"), inf("real_de_las_palmas", "castile", *[1] * escort, face="M"),
             ctrl={"real_de_las_palmas": "castile"})
    t = tab(gv, turn=3, who="muslim")
    t.put(tm_impulse=IMP.grant(t.gv["tm_impulse"], 3, "muslim", "TM-111", guanche_ok=True))
    assert not OK(t.move("muslim", "telde", "real_de_las_palmas", {"cls": "guanche|reg|", "n": 3}))
    if escort:                                         # her militia leaves her by avoiding the battle
        st = on_to(t, "avoid")
        dice(monkeypatch, 6, 6, then=1)
        assert not OK(t.post("spain", "/tm/engagement", action="avoid", data={"to": st["pending"]["destinations"][0], "picks": [M("castile", 1)]}))
    on_to(t)
    assert WHERE(t, "isabella") == "turn_track" and not CAUGHT(t)


# ── RBB-4: who is besieged when a rival besieger of an independent key is beaten in the field (13.1, 15.1) ────

def _milan(tab, monkeypatch):
    milanese = [{"kind": "unit", "space": "milan", "ctype": "independent.reg.2-1", "v": 1} for _ in range(4)]
    gv = _gv(milanese, _u("milan", "france", 5), _u("turin", "castile", 6), _lead("turin", B.GREAT_CAPTAIN),
             ctrl={"turin": "castile", "milan": "independent"}, war=[("france", "spain")])
    t = tab(SG.record(gv, "milan", "france", ["france"], None, ["independent"], 3, 0), who="spain")
    dice(monkeypatch, then=1)
    assert not OK(t.move("spain", "turin", "milan", R("castile", 6), LEAD(B.GREAT_CAPTAIN)))
    on_to(t, "b_cdef")
    dice(monkeypatch, *[6] * 6, then=1)
    on_to(t)
    return t


def test_rbb4_the_independents_inside_are_the_besieged(tab, monkeypatch):
    t = _milan(tab, monkeypatch)
    x = t.gv["tm_sieges"]["milan"]
    assert (x["besieger"], x["defender"], x["def_powers"]) == ("spain", None, ["independent"])
    # a siege saved before, in the name of the beaten: its leaders are nobody's prisoners all the same
    old = dict(x, defender="france")
    gv, _how = SG._leave(t.gv, 4, "milan", old, None)
    assert next(m["space"] for m in gv["tm_markers"] if m.get("id") == B.GREAT_CAPTAIN) == "turn_track"


# ── FAQB-1, FAQB-2: the immediate assaults (TM-055, TM-052) ──────────────────────────────────────────────────

def _port(tab, monkeypatch, besiegers, by, **hands):
    dice(monkeypatch, then=1)
    gv = _gv(_u("malaga", "nasrid", 1), _u("malaga", "castile", besiegers), ctrl={"malaga": "nasrid"}, war=[("nasrid", "spain")])
    t = tab(SG.record(gv, "malaga", "spain", ["castile"], "muslim", ["nasrid"], 3, 0), who="spain")
    give(t, by, "TM-055", "Sabotaged Port Entrance")
    return t


@pytest.mark.parametrize("by", ["spain", "france"])
def test_faqb1_an_assault_the_rains_prohibit_is_not_the_spaces_one(tab, monkeypatch, by):
    t = _port(tab, monkeypatch, 4, by)
    give(t, "france", "TM-059", "Torrential Rains")
    was = t.gv["tm_sieges"]["malaga"]
    assert not OK(t.post("spain", "/tm/assault", space="malaga", picks=[R("castile", 4)]))
    while t.st["waiting"][0] != "france":
        assert not OK(t.post(t.st["waiting"][0], "/tm/engagement", action="pass", data={}))
    assert not OK(t.post("france", "/tm/engagement", action="card", data={"nid": "TM-059"}))
    now = t.gv["tm_sieges"]["malaga"]
    assert not t.st and not now["assaults"] and not now["assault_at"] and not was["assaults"]
    if by == "spain":                                  # another of its own is prohibited for the rest of the impulse
        assert t.post("spain", "/tm/assault", space="malaga", picks=[R("castile", 4)]).status_code == 400
    assert not OK(t.post(by, "/tm/assault", space="malaga", picks=[], card="TM-055"))
    assert t.log("tm_assault_start")[-1]["by"] == by


def test_faqb2_the_besieger_chooses_the_formation_of_another_s_card(tab, monkeypatch):
    """The owner's ruling of 28 Dec 2026: his units, his choice; asked only when they are more than one formation."""
    t = _port(tab, monkeypatch, 5, "france")
    look = t.call("france", "GET", "/tm/odds", space="malaga", card="TM-055")      # five: as many as a formation has
    assert look.status_code == 200 and look.json()["odds"]
    assert not OK(t.post("france", "/tm/assault", space="malaga", picks=[R("castile", 1)], card="TM-055"))      # what he sends counts for nothing
    assert t.st["step"] == "a_formation" and t.st["waiting"] == ["spain"] and not t.log("tm_assault_start")
    say = lambda who, n: t.post(who, "/tm/engagement", action="formation", data={"picks": [R("castile", n)] if n else []})
    assert say("france", 4).status_code >= 400
    for n, why in ((0, "Choose the formation"), (5, "single formation"), (6, "among the besieging units")):
        r = say("spain", n)
        assert r.status_code == 400 and why in r.text, r.text
    look = t.call("spain", "GET", "/tm/odds", space="malaga", picks='[{"cls": "castile|inf|R", "n": 4}]', card="TM-055", faction="spain")
    assert look.status_code == 200 and look.json()["odds"]
    assert not OK(say("spain", 4))
    d = t.log("tm_assault_start")[-1]
    assert d["what"].startswith("4") and (d["by"], d["player"]) == ("france", "spain")
    on_to(t)
    assert not t.st or t.st["step"] == "done"


def test_faqb2_one_formation_assaults_with_nobody_asked(tab, monkeypatch):
    t = _port(tab, monkeypatch, 4, "france")
    assert not OK(t.post("france", "/tm/assault", space="malaga", picks=[], card="TM-055"))
    assert t.log("tm_assault_start")[-1]["what"].startswith("4")

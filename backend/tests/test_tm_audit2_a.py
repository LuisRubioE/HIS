"""TM: the second external audit, its findings on the map's data, on the Ottomans, the
Beltranejos and the Moriscos as powers, and on unrest in the card draw. Each case is one
finding, on the real map with only the pieces it needs."""
import copy
import json
import pathlib
import shutil
import subprocess
from types import SimpleNamespace as NS

import pytest

from app.castle import deck_engine as de
from app.castle import models as cm
from app.castle.games.tm import actions as A
from app.castle.games.tm import alcacovas as AL
from app.castle.games.tm import assault as AS
from app.castle.games.tm import battle as B
from app.castle.games.tm import borgia as BG
from app.castle.games.tm import deals as TD
from app.castle.games.tm import engagement as E
from app.castle.games.tm import events as EV
from app.castle.games.tm import impulses as IMP
from app.castle.games.tm import movecheck as C
from app.castle.games.tm import naval as N
from app.castle.games.tm import sieges as SG
from app.castle.games.tm import spring as SP
from tests.test_rules_tm_engagement import D
from tests.test_rules_tm_events import FakeEv, _play
from tests.test_tm_audit_move import _gv, _hard, _lead, _ship, _u
from tests.test_tm_play_a import _api, _game, _get


def _unit(sid, ctype, n=1, **more):
    return [dict({"kind": "unit", "space": sid, "ctype": ctype, "v": 1}, **more) for _ in range(n)]


def _turks(sid, n=1):
    return _unit(sid, "ottoman.reg.1", n)


def _moors(sid, n=1):
    return _unit(sid, "morisco.reg.1", n)


def _unrest(*sids):
    return [{"kind": "status", "type": "unrest", "space": s} for s in sids]


def _ev(gv):
    return dict(gv, tm_vp={"store": {p: [] for p in EV.PLAYERS}, "flags": {}})


def _values(gv, player, action, turn=5):
    return {o["value"] for o in A.choices(gv, turn, player, action)}


def _port(gv, turn=5):
    return NS(game_variables=gv, current_turn=turn, players=[])


def _portugal(gv, cp=5, ext=None, turn=5):
    """Portugal's open impulse, of a card or extended by a resource."""
    row = {"n": 1, "player": "portugal", "kind": "ops", "card": "C", "cp": cp + (ext or 0), "grants": {}}
    if ext:
        row["extensions"] = [{"card": "Gold", "cp": ext}]
    return dict(gv, tm_impulse={"turn": turn, "n": 1, "current": "spain", "passes": 0, "log": [row]})


# ── the map: MAP-1 to MAP-11 ─────────────────────────────────────────────────

@pytest.mark.parametrize("a,b,joined", [
    ("bayonne", "fuenterrabia", True), ("malaga", "granada", False), ("ceuta", "badis", False),
    ("paris", "bourges", False), ("corunna", "leon", False), ("naples", "atella", False)])
def test_map_1_to_6_the_roads_are_the_printed_ones(a, b, joined):
    assert a in D["spaces"] and b in D["spaces"]
    assert (b in E.neighbours(a), a in E.neighbours(b)) == (joined, joined)


def test_map_7_anaza_is_a_simple_space():
    assert D["spaces"]["anaza"]["type"] == "simple" and not E.fortified({}, "anaza")
    # a game with a siege there from before: it goes on
    assert E.fortified({"tm_sieges": {"anaza": {"besieger": "spain", "powers": ["castile"], "since_impulse": 1, "turn": 1}}}, "anaza")


def test_map_8_paris_is_a_french_home_key_and_its_control_nobody_elses():
    gv = _gv(_u("bourges", "castile", 4), _lead("paris", "albret"), war=[("spain", "france")])
    assert E.fortified(gv, "paris") and SG.besiegeable(gv, 5, "paris", ["castile"])
    st = {"to": "paris", "turn": 5, "picks": [{"cls": "castile|inf|R", "n": 4}], "mover": "spain",
          "battle": {"att": {"player": "spain", "powers": ["castile"]}, "def": {"players": ["france"], "powers": ["france"]}}}
    held = _gv(_u("paris", "castile", 4), war=[("spain", "france")])
    after, rep = AS._take(held, st)
    assert "Paris" in rep["no_control"] and E.board(after, 5).controller("paris") == "france"


def test_map_9_three_ottoman_counters_have_crossed_swords():
    assert D["catalog"]["ottoman.reg.1w"]["count"] == 3
    gv = _gv(_turks("fez", 8), _unit("fez", "ottoman.reg.1w", 3))
    g = _port(gv)
    kinds = {r["cls"]: r for r in SP._classes_at(g, "north_africa", "fez", gv["tm_markers"], {"placed": {}})}
    assert sum(r["total"] for c, r in kinds.items() if c.startswith("ottoman")) == 11


def test_map_10_tunis_ragusa_and_the_canaries_are_independent_homes():
    assert all(de.tm_independent_home({}, s) for s in ("tunis", "ragusa", "anaza", "la_gomera", "lucca"))
    assert not any(de.tm_independent_home({}, s) for s in ("naples", "fez", "paris", "venice"))


def test_map_11_ragusa_zara_and_bastia_are_not_italy():
    assert {D["spaces"][s]["zone"] for s in ("ragusa", "zara")} == {"Dalmatia"} and D["spaces"]["bastia"]["zone"] == "Corsica"
    # 21.7 names Corsica with Italy, Sardinia and Sicily: what is said of all four keeps it
    assert "Corsica" in A.ITALY_ZONES and "Corsica" in BG.VP_ZONES and not {"Dalmatia"} & (set(A.ITALY_ZONES) | set(BG.VP_ZONES))
    split = {"rulers": {"spain": "ferdinand_ii"}}                                   # 20.5: Castilians to Italy only with the event
    assert SP.entry_problem(split, "cartagena", "genoa", {"castile"}, []) and not SP.entry_problem(split, "cartagena", "ragusa", {"castile"}, [])


# ── 20.2: the Ottomans are North African units (RULE-1, RULE-A1, RULE-11) ────

def test_rule_1_ottomans_share_the_wars_of_north_africa():
    war = _gv(_turks("algiers", 4), war=[("spain", "north_africa")], algiers_regency=True)
    for q in ("spain", "castile", "aragon"):
        assert E.at_war(war, "ottoman", q) and E.at_war(war, q, "ottoman") and N.naval_war(war, "ottoman", q)
    calm = _gv(peace=[("portugal", "north_africa")])
    assert not E.at_war(calm, "ottoman", "portugal")
    assert E.friendly(calm, "ottoman", "nasrid") and E.friendly(calm, "north_africa", "ottoman")


def test_rule_1_otranto_is_attacked_and_attacks():
    gv = _gv(_u("bari", "aragon", 4), _turks("otranto", 4), _lead("bari", "gran_capitan"),
             ctrl={"otranto": "north_africa", "bari": "aragon"}, war=[("spain", "north_africa")])
    assert not _hard(gv, "bari", "otranto", ["aragon"], 5) and E.defenders_in(gv, "otranto", ["aragon"]).keys() == {"ottoman"}
    assert not _hard(gv, "otranto", "bari", ["ottoman"], 5)
    peace = _gv(_u("bari", "aragon", 4), _turks("otranto", 4), ctrl={"otranto": "north_africa", "bari": "aragon"},
                peace=[("spain", "north_africa")])
    assert _hard(peace, "bari", "otranto", ["aragon"], 5)


def test_rule_1_ottomans_deploy_and_count_for_the_north_african_home_card():
    gv = _gv(_turks("algiers", 4), ctrl={"algiers": "north_africa"}, algiers_regency=True)
    g = _port(gv)
    assert "algiers" in SP.home_keys_with_troops(g, "north_africa", {"placed": {}})
    assert {r["cls"]: r["needs_multi"] for r in SP._classes_at(g, "north_africa", "algiers", gv["tm_markers"], {"placed": {}})} \
        == {"ottoman|reg|": False}
    home = {"turn": 5, "n": 1, "current": "portugal", "passes": 0, "log": [
        {"n": 1, "player": "muslim", "kind": "ops", "card": "Sultanate", "cp": 5, "home": ["north_africa"], "grants": {}}]}
    ask = lambda q: IMP.home_refusal(home, 5, "muslim", "move_clear", [q])
    assert ask("ottoman") is None and ask("north_africa") is None and "11.0" in ask("nasrid")


def test_rule_a1_a_space_won_by_ottomans_gets_a_north_african_marker():
    gv = _gv(_turks("palermo", 4), war=[("spain", "north_africa")])
    st = {"to": "palermo", "turn": 6, "picks": [{"cls": "ottoman|reg|", "n": 4}], "mover": "muslim",
          "battle": {"att": {"player": "muslim", "powers": ["ottoman"]}, "def": {"players": ["spain"], "powers": ["aragon"]}}}
    after, rep = AS._take(gv, st)
    assert E.board(after, 6).controller("palermo") == "north_africa" and rep["control"] == "North Africa"


@pytest.mark.parametrize("gone", [False, True])
def test_rule_11_rega_8_who_may_form_with_the_moriscos(gone):
    say = lambda units, *lids: C.formation_problem([m for u in units for m in u], [m for x in lids for m in _lead("granada", x)],
                                                    {"nasrids_surrender": gone})
    moor, na, turk = _moors("granada"), _u("granada", "north_africa"), _turks("granada")
    for other in (na, turk):
        assert say((moor, other))                                             # no leader of both
        assert bool(say((moor, other), "boabdil")) == gone                    # 20.1: "never in the same formation" after it
    nasrid = _u("granada", "nasrid")
    assert bool(say((nasrid, turk))) == (not gone) and not say((nasrid, turk), "boabdil")      # 22.1: then North African both
    assert not say((na, turk)) and bool(say((nasrid, moor))) == gone


# ── 9.2, 9.4: Beltranejos, Catalans, Moriscos (RULB-2, PLAY-4, REGA-2, REGA-7) ──

def test_rulb_2_france_and_the_beltranejos_are_allies_while_portugal_and_france_are():
    gv = _gv(_u("vitoria", "france", 2), _u("burgos", "beltranejos", 1), allied=[("portugal", "france")], ctrl={"burgos": "beltranejos"})
    assert E.friendly(gv, "france", "beltranejos") and E.friendly(gv, "beltranejos", "france")
    assert not _hard(gv, "vitoria", "burgos", ["france"])
    for off in (dict(gv, peace_alcacovas=True), _gv(peace=[("portugal", "france")])):
        assert not E.friendly(off, "france", "beltranejos")


def test_play_4_catalans_may_enter_roussillon_and_no_other_french_space():
    gv = _gv(_u("gerona", "catalonia", 2), ctrl={"perpignan": "france", "ceret": "france"}, allied=[("france", "spain")])
    for s in ("perpignan", "ceret"):
        assert E.barred(gv, "catalonia", s) is None
        assert not any("9.4" in w for w in _hard(gv, "gerona", s, ["catalonia"]))
    assert "9.4" in E.barred(gv, "catalonia", "segovia") and E.barred(gv, "beltranejos", "perpignan")


def test_rega_2_the_spring_keeps_the_beltranejos_in_their_spaces():
    gv = _gv(_u("toro", "beltranejos", 2), allied=[("portugal", "france")],
             ctrl={s: "beltranejos" for s in ("toro", "sanabria", "burgos", "vitoria", "vizcaya", "fuenterrabia")})
    g = _port(gv, 2)
    assert "bayonne" in SP.destinations(g, "beltranejos", "toro", 1, units=())               # an ally's, and the road goes there
    dests = SP.destinations(g, "beltranejos", "toro", 1)
    assert "sanabria" in dests and all(E.barred(gv, "beltranejos", s) is None for s in dests)
    with pytest.raises(ValueError, match="9.4"):
        SP._barred_dest(g, {"beltranejos|inf|R": 1}, "bayonne")


def test_rega_7_portugal_enters_a_space_the_moriscos_hold():
    base = dict(ctrl={"loja": "portugal", "alhama": "castile"}, nasrids_surrender=True)
    gv = _gv(_u("loja", "portugal", 3), _moors("alhama"), war=[("portugal", "north_africa")], **base)
    gv["tm_markers"] = [m for m in gv["tm_markers"] if not (m.get("kind") == "control" and m.get("space") == "alhama")] \
        + [{"kind": "control", "space": "alhama", "power": "nasrid", "shape": "hex", "lost": True}]
    assert E.board(gv, 6).controller("alhama") == "nasrid" and not _hard(gv, "loja", "alhama", ["portugal"], 6)
    calm = copy.deepcopy(gv)
    from app.castle.games.tm import diplomacy as DIP
    DIP._set_relation(calm, "portugal", "north_africa", None)
    assert _hard(calm, "loja", "alhama", ["portugal"], 6)


# ── 20.1: Gibraltar's truce and the Moriscos (RULE-7, RULE-10) ───────────────

def test_rule_7_the_spring_leaves_aragonese_and_north_africans_out_of_gibraltar():
    gv = _gv(_u("fez", "north_africa", 1), ctrl={"gibraltar": "nasrid", "tangier": "north_africa"})
    g = _port(gv, 2)
    assert "gibraltar" not in SP.destinations(g, "north_africa", "fez", 1)
    assert "gibraltar" not in SP.event_destinations(g, "north_africa", "fez", 1)
    assert "gibraltar" in SP.destinations(g, "north_africa", "fez", 1, units=())             # a leader alone
    g.game_variables = dict(gv, muley_hacen_zahara=True)
    assert "gibraltar" in SP.destinations(g, "north_africa", "fez", 1)                       # the truce is over
    with pytest.raises(ValueError, match="Gibraltar"):
        SP._barred_dest(_port(gv, 2), {"aragon|inf|R": 1}, "gibraltar")


def test_rule_10_moriscos_neither_intercept_nor_avoid_nor_retreat_out_of_nasrid_homes():
    gv = _gv(_moors("baza", 3), _u("villena", "castile", 1), ctrl={"calatrava": "nasrid", "villena": "nasrid"}, muley_hacen_zahara=True)
    out = ["calatrava", "villena"]                                              # next to Baza, not Nasrid homes
    assert all(E.barred(gv, "morisco", s) for s in out)
    assert "calatrava" not in E.avoid_destinations(gv, 5, "baza", "guadix", "morisco")
    assert "calatrava" in E.avoid_destinations(_gv(_u("baza", "nasrid", 3), ctrl={"calatrava": "nasrid"}), 5, "baza", "guadix", "nasrid")
    # beaten, or out of a siege: the same bar, unless there is no other way for the rest of the stack
    assert E.open_to(gv, "baza", ["morisco"], ["calatrava", "guadix"]) == ["guadix"] and E.open_to(gv, "baza", ["morisco"], out) == []
    mixed = _gv(_moors("baza"), _u("baza", "nasrid"), muley_hacen_zahara=True)      # at war: in the truce 20.1 bars the Nasrids too
    assert E.open_to(mixed, "baza", ["morisco", "nasrid"], out) == out
    # an interception: from Baza into Calatrava, where a Castilian passes
    gv = _gv(_moors("baza", 3), _u("cordoba", "castile", 2), ctrl={"calatrava": "castile", "cordoba": "castile"}, muley_hacen_zahara=True)
    assert not [c for c in E.intercept_candidates(gv, 5, "cordoba", "calatrava", ["castile"], "spain") if "morisco" in c["powers"]]


# ── 12.2, 12.4: control from next door, by power (RULC-4) ────────────────────

def test_rulc_4_only_the_enemies_of_the_power_that_acts_bar_it():
    sid, a, b = "trujillo", "plasencia", "talavera"
    # Portugal at peace with Spain; the Beltranejos at war with Castile, as always
    foe = _gv(_u(a, "portugal"), _u(b, "castile"), peace=[("portugal", "spain")])
    assert E.at_war(foe, "beltranejos", "castile") and not E.at_war(foe, "portugal", "castile")
    assert A._adjacent_powers(foe, sid, "portugal") == ["portugal"]
    theirs = _gv(_u(a, "beltranejos"), _u(b, "castile"), peace=[("portugal", "spain")])
    assert A._adjacent_powers(theirs, sid, "portugal") == []
    war = _gv(_u(a, "portugal"), _u(b, "castile"), war=[("portugal", "spain")])
    assert A._adjacent_powers(war, sid, "portugal") == []


# ── TM-107 Resistance of the Beltranejos (RULE-5, REGA-4, EV5-5, EV2-10) ─────

def _back(*groups, **extra):
    """The Beltranejos surrendered and back in Tui and Sanabria."""
    return _gv(_u("tui", "beltranejos"), _u("sanabria", "beltranejos"), *groups,
               ctrl={"tui": "beltranejos", "sanabria": "beltranejos"},
               **dict({"beltranejos_surrender": True, "tui_key": True}, **extra))


def test_rule_5_the_returned_beltranejos_act_with_one_resource_in_one_impulse():
    pick = [{"cls": "beltranejos|inf|R", "n": 1}]
    move = lambda g: " | ".join(C.check(g, 5, "sanabria", "leon", pick)["hard"])
    ask = lambda g, cp=1, act="move_clear": IMP.beltranejos_refusal(g, 5, "portugal", act, ["beltranejos"], cp)
    gv = _portugal(_back())
    assert "never a card" in ask(gv) and "20.4" in ask(gv)
    ext = _portugal(_back(), ext=2)
    assert ask(ext) is None and ask(ext, 3)
    spent = IMP.resource_mark(ext, 5, IMP.RESISTANCE_ACTIVE, 1)
    assert spent["tm_resistance_active"] == {"turn": 5, "n": 1, "cp": 1} and ask(spent) is None and "single resource" in ask(spent, 2)
    later = copy.deepcopy(spent)
    later["tm_impulse"]["log"].append({"n": 2, "player": "portugal", "kind": "ops", "cp": 2, "extensions": [{"card": "Ivory", "cp": 2}]})
    assert "one impulse a turn" in ask(later)
    # before the surrender, and for Portugal's own units, nothing of this
    assert IMP.beltranejos_refusal(gv, 5, "portugal", "move_clear", ["portugal"], 1) is None
    assert IMP.resistance_refusal(_portugal(_gv()), 5, 1) is None
    assert "never a card" in move(gv) and "20.4" not in move(ext)                            # on the map too


def test_rega_4_they_recruit_in_tui_and_sanabria_only_and_with_the_resource():
    ext = _portugal(_back(_u("a_coruna", "beltranejos")), ext=2)
    assert {"tui", "sanabria"} <= _values(ext, "portugal", "militia")
    beltr = {s for s, x in D["spaces"].items() if x.get("home") == "beltranejos"}
    assert _values(ext, "portugal", "militia") & beltr <= {"tui", "sanabria"}
    assert not _values(_portugal(_back()), "portugal", "militia") & beltr                    # a card's CP
    gv, rep = A.execute(ext, 5, "portugal", "militia", "tui")
    assert rep["resistance"] and sum(E.n_units(f["units"]) for q, f in E.land_at(gv, "tui").items() if q == "beltranejos") == 2


def test_rule_5_they_assault_at_once_as_under_the_peace():
    assert AS._alcacovas_rules({"peace_alcacovas": True}, ["beltranejos"])
    assert AS._alcacovas_rules({"beltranejos_surrender": True, "tui_key": False}, ["beltranejos"])
    assert not AS._alcacovas_rules({"beltranejos_surrender": True}, ["beltranejos"])
    assert not AS._alcacovas_rules({"peace_alcacovas": True}, ["portugal"])


def test_ev5_5_through_the_routes(new_game, admin_api, player_api, db):
    gid = _game(new_game, admin_api, db)
    api = _api(player_api, "portugal")

    def put(ext):
        g = _portugal(_back(), ext=ext, turn=1)
        de._tm_save_gv(db, _get(db, gid), dict(_get(db, gid).game_variables, tm_markers=g["tm_markers"], tm_impulse=g["tm_impulse"],
                                               beltranejos_surrender=True, tui_key=True))
        db.commit()
    body = {"action": "militia", "choice": "tui"}
    put(None)
    r = api("POST", f"/games/{gid}/tm/actions", params={"faction": "portugal"}, ok=False, json=body)
    assert r.status_code == 400, r.text
    put(2)
    r = api("POST", f"/games/{gid}/tm/actions", params={"faction": "portugal"}, ok=False, json=body)
    assert r.status_code < 300, r.text
    assert _get(db, gid).game_variables["tm_resistance_active"] == {"turn": 1, "n": 1, "cp": 1}


def test_ev2_10_tordesillas_ends_the_resistance_too(new_game, db):
    from tests.test_tm_impulse_flow import _game as game_of
    game, _ps = game_of(new_game, db)
    gv = _back(peace_alcacovas=True)
    game.game_variables = dict(game.game_variables, **gv)
    assert de.tm_tordesillas(db, game, 5, 5, None, "t")
    gv = game.game_variables
    assert not any(E._power(m) == "beltranejos" for m in gv["tm_markers"] if m.get("kind") in ("unit", "leader"))
    assert E.board(gv, 5).controller("tui") == "castile" and "tui_key" not in gv and gv["beltranejos_surrender"]
    db.rollback()


def test_rule_6_the_support_needs_france_and_portugal_allied():
    at = (_u("burgos", "portugal", 2), _lead("burgos", "alfonso_v"), _u("burgos", "france", 4))
    assert AL.support(_gv(*at, allied=[("france", "portugal")])) == "burgos"
    assert AL.support(_gv(*at, war=[("france", "portugal")])) is None
    assert AL.support(_gv(*at, peace=[("france", "portugal")])) is None


# ── 12.4: unrest in the card draw (TAB-1, REGC-5) ────────────────────────────

def _draw(gv, faction, turn):
    b = de._TmBoard(_port(gv, turn), turn)
    return {c["name"] for c in de._tm_card_checks(b, faction, turn) if c["eligible"]}, de._tm_card_markers(b, faction)


def test_tab_1_a_space_in_unrest_gives_no_roll_and_no_card():
    gv = _gv(ctrl={"perpignan": "france"})
    calm, _n = _draw(gv, "spain", 2)
    assert {"Valencia", "Sicily"} <= calm
    now, _n = _draw(dict(gv, tm_markers=gv["tm_markers"] + _unrest("valencia", "palermo")), "spain", 2)
    assert now == calm - {"Valencia", "Sicily"}
    assert "Perpignan" in _draw(gv, "france", 2)[0]
    assert "Perpignan" not in _draw(dict(gv, tm_markers=gv["tm_markers"] + _unrest("perpignan")), "france", 2)[0]


def test_regc_5_own_keys_in_unrest_count_as_lost_for_the_charisma():
    gv = _gv(ctrl={"ceuta": "portugal"})
    for faction, keys in (("muslim", ("fez", "tangier")), ("portugal", ("coimbra", "oporto"))):
        base = _draw(gv, faction, 3)[1]
        one, two = (_draw(dict(gv, tm_markers=gv["tm_markers"] + _unrest(*keys[:n])), faction, 3)[1] for n in (1, 2))
        assert (one, two) == (base, base - 1), faction


# ── the events (EV1-16, PLAY-2, EV2-14, EV4-1, EV4-11, EV4-12, EV4-15, EV5-11) ──

def _options(form):
    return {o["value"] for f in form["fields"] for o in f.get("options") or []}


def test_play_2_joanna_rolls_where_portugal_alone_has_units():
    gv = _ev(_gv(_unit("trujillo", "portugal.cav.2-1"), _u("atienza", "beltranejos"), _u("arevalo", "castile"),
                 ctrl={s: "beltranejos" for s in ("trujillo", "atienza", "arevalo")}, allied=[("portugal", "france")]))
    port = FakeEv(gv, dice=[1] * 20)
    _play(port, "TM-004", "portugal")
    EV.answer(port, "portugal", {"option": "a"})
    EV.answer(port, "portugal", {"group": "b"})
    rolled = {x.rsplit(" ", 1)[0] for e in port.logged("tm_event") for x in e.get("units") or []}
    assert "Trujillo" in rolled and not {"Atienza", "Arevalo", "Arévalo"} & rolled


def test_ev2_14_genoa_in_unrest_does_not_count_for_the_spice_trade():
    gv = _ev(_gv(ctrl={"genoa": "france"}))
    assert EV._spice_begin(FakeEv(gv), "france")
    assert EV._spice_begin(FakeEv(dict(gv, tm_markers=gv["tm_markers"] + _unrest("genoa"))), "france") is None


def test_ev4_1_paris_is_no_target_of_the_five_events():
    militia = [{"kind": "unit", "space": s, "ctype": "france.inf.1", "v": 1, "face": f} for s in ("paris", "orleans")
               for f in "RRRMMM"]
    gv = _ev(_gv(militia, _lead("paris", "la_tremoille"), _lead("orleans", "albret")))
    assert {s["space"] for s in EV.famine_stacks(gv, "spain")} == {"orleans"}
    assert {o["value"] for o in EV._leaders_on_map(gv)} == {"albret"}
    assert {s for s, _q, _n in EV._militia_stacks(gv)} == {"orleans"}
    assert _options(EV._shortage_begin(FakeEv(gv), "spain")) == {"orleans|france"}
    assert "paris" not in EV._tribute_spaces(_gv(), 1, "france")


def test_ev4_11_city_state_rebels_offers_the_home_powers_of_today():
    h = EV._rebel_homes
    assert h({}, "barcelona") == ["catalonia", "aragon"] and h({"catalans_surrender": True}, "barcelona") == ["aragon"]
    assert h({}, "toledo") == ["beltranejos", "castile"] and h({"beltranejos_surrender": True}, "toledo") == ["castile"]
    assert h({}, "naples") == ["naples"] and h({"naples_dissolved": True}, "naples") == ["independent"]
    assert h({}, "algiers") == ["independent"] and h({"algiers_regency": True}, "algiers") == ["north_africa"]
    assert h({"nasrids_surrender": True}, "malaga") == ["nasrid"]                             # the Moriscos rebel there (20.1)


def test_ev4_12_no_unrest_in_a_berber_space_before_turn_4():
    gv = _gv()
    berber = {s for s, x in D["spaces"].items() if x.get("berber")}
    assert berber and not berber & set(EV._main_spaces(E.board(gv, 3))) and berber <= set(EV._main_spaces(E.board(gv, 4)))
    assert not berber & set(EV._tribute_spaces(gv, 3, "muslim")) and berber & set(EV._tribute_spaces(gv, 4, "muslim"))


def test_ev4_15_a_fortress_makes_a_space_a_target_of_the_rebels():
    simple = next(s for s, x in D["spaces"].items() if x.get("home") == "nasrid" and x.get("type") == "simple" and not x.get("home2"))
    gv = _gv(ctrl={simple: "castile"})
    assert simple not in EV.rebel_targets(gv, 5)
    gv["tm_markers"].append({"kind": "status", "type": "fortress", "space": simple})
    assert E.fortified(gv, simple) and simple in EV.rebel_targets(gv, 5)
    assert "paris" not in EV.rebel_targets(_gv(ctrl={"paris": "castile"}), 5)


def test_ev5_11_nobody_is_placed_or_displaced_to_a_berber_space_before_turn_4():
    berber = {s for s, x in D["spaces"].items() if x.get("berber")}
    spots = lambda t: {v.split("|")[-1] for v in _options(EV._reinf_begin(_at_turn(_gv(), t), "muslim"))}
    assert not spots(3) & berber and spots(4) & berber
    ok = lambda s: E.fortified({}, s)
    assert not any(berber & set(EV._nearest_all(_gv(), 3, s, ok)) for s in ("almeria", "melilla", "badis"))
    assert EV._nearest_all(_gv(), 3, "almeria", lambda s: s == "oran") == [] and EV._nearest_all(_gv(), 4, "almeria", lambda s: s == "oran")


def _at_turn(gv, turn):
    port = FakeEv(_ev(gv))
    port.turn = lambda: turn
    return port


# ── the page: "Cards next turn" as the server deals them (PAGE-4) ────────────

def test_page_4_the_page_reads_the_card_markers_as_the_server(tmp_path):
    if not shutil.which("node"):
        pytest.skip("node is not here")
    js = (pathlib.Path(__file__).resolve().parents[2] / "frontend/castle/static/js/tm-map.js").read_text(encoding="utf-8")
    part = lambda a, b: js[js.index(a):js.index(b, js.index(a))]
    code = part("const naKeys", "const ARAGON_KINGDOMS") + part("function derivedCardMarkers", "// Cards dealt from the deck") \
        + part("function inUnrest", "function objectiveHolder")
    wars = [{"kind": "unit", "space": w, "ctype": "independent.reg.2-1", "v": 1} for w in ("war_burgundy", "war_brittany")]
    keys = ("rome", "ceuta", "marrakech", "fez", "tangier", "tlemcen", "algiers", "coimbra", "oporto", "lisbon")
    cases = [_gv(wars, ctrl={"rome": "north_africa"}), _gv(wars[:1], _unrest("fez", "algiers"), ctrl={"algiers": "north_africa"}, algiers_regency=True),
             _gv(_unrest("coimbra", "oporto")), _gv(_unrest("fez"), ctrl={"algiers": "castile"}, algiers_regency=True), _gv()]
    for gv in cases:
        b = de._TmBoard(_port(gv, 5), 5)
        page = {"gv": {k: gv[k] for k in ("algiers_regency",) if k in gv}, "ctrl": {k: b.controller(k) for k in keys},
                "own": {k: b.player_of(b.controller(k)) for k in keys}, "wars": [w for w in ("war_burgundy", "war_brittany", "tribal_insurrection") if b.busy(w)],
                "ms": [m for m in gv["tm_markers"] if m["kind"] in ("status", "piece")]}
        (tmp_path / "t.mjs").write_text(f"""const P = {json.dumps(page)}, S = {{ game: {{ game_variables: P.gv }}, markers: P.ms }};
const warOn = w => P.wars.includes(w), spaceOf = id => ({{ id, name: id }}), inPlay = () => true, papacyAllyPlayer = () => null;
const controllerOf = id => P.ctrl[id], heldBy = (pl, id) => P.own[id] === pl;
{code}
console.log(JSON.stringify(['muslim', 'portugal', 'france'].map(p => derivedCardMarkers(p).reduce((n, m) => n + m.sign, 0))));""", encoding="utf-8")
        out = json.loads(subprocess.run(["node", str(tmp_path / "t.mjs")], capture_output=True, check=True, timeout=60).stdout)
        assert out == [de._tm_card_markers(b, p) for p in ("muslim", "portugal", "france")]

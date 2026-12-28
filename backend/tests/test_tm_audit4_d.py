"""TM: the fourth audit of December 2026, the sea: the naval battle of a war that breaks out (9.4), the Naos,
the piracy, the ports."""
import copy

import pytest

from app.castle import deck_engine as de, models as cm
from app.castle.games.tm import diplomacy as DIP
from app.castle.games.tm import engagement as E
from app.castle.games.tm import naval as N
from app.castle.games.tm import open_questions as OQ
from tests.test_rules_tm_engagement import Fake
from tests.test_tm_audit2_f import card, dice
from tests.test_tm_audit3_a import R, tab  # noqa: F401  (the fixture)
from tests.test_tm_audit_move import _gv, _ship, _u  # noqa: F401

FOUR = ("muslim", "portugal", "spain", "france")


def _sea(*ships, war=(), **extra):
    gv = _gv(war=war, **extra)
    gv["tm_markers"] = [m for m in gv["tm_markers"] if not str(m.get("ctype", "")).endswith(".ns")]
    gv["tm_markers"] += [copy.deepcopy(m) for z, p in ships for m in _ship(z, p)]
    gv.pop(N.SEA_WARS, None)
    return gv


# ── CORD-4: only the ships of the two powers now at war (9.4) ────────────────

def _peace(gv, *pairs):
    for a, b in pairs:
        DIP._set_relation(gv, a, b, None)
    return gv


def test_cord4_the_papal_squadron_of_an_ally_is_not_in_its_wars():
    gv = _peace(_sea(("tyrrhenian", "papacy"), ("tyrrhenian", "spain"), papacy_ally="france"), ("spain", "france"))
    DIP._set_relation(gv, "spain", "france", "war")
    assert N.SEA_WARS not in gv and not N.outbreak_waits(gv, 4) and OQ.held(gv, 4) is None


def test_cord4_nor_the_beltranejos_in_those_of_portugal():
    gv = _peace(_sea(("cadiz", "beltranejos"), ("cadiz", "north_africa")), ("portugal", "north_africa"))
    DIP._set_relation(gv, "portugal", "north_africa", "war")
    assert N.SEA_WARS not in gv


def test_cord4_a_war_on_the_papacy_is_not_its_allys():
    gv = _peace(_sea(("lion", "spain"), ("lion", "france"), papacy_ally="spain"), ("spain", "france"), ("france", "papacy"))
    DIP._set_relation(gv, "france", "papacy", "war")
    assert N.SEA_WARS not in gv
    gv["tm_markers"] += _ship("tyrrhenian", "papacy") + _ship("tyrrhenian", "france")
    _peace(gv, ("france", "papacy"))
    DIP._set_relation(gv, "france", "papacy", "war")
    assert N._shared(gv, 4, "france", "papacy") == ["tyrrhenian"]


@pytest.mark.parametrize("papal, real", (("lion", "tyrrhenian"), ("tyrrhenian", "lion")))
def test_cord4_the_true_battle_is_fought_wherever_the_papal_ships_are(papal, real):
    gv = _peace(_sea((papal, "papacy"), (papal, "spain"), (real, "france"), (real, "spain"), papacy_ally="france"), ("spain", "france"))
    DIP._set_relation(gv, "spain", "france", "war")
    port = Fake(dict(gv, tm_window_cfg={}), dice=[6, 6, 1, 1] + [3] * 40)
    assert N.outbreaks(port)
    assert [x["place"] for x in port.logged("tm_naval_outbreak")] == [N.mv.place_name(real)]


def test_cord4_a_papal_squadron_beside_the_french_does_not_fight():
    gv = _peace(_sea(("lion", "papacy"), ("lion", "spain"), ("lion", "france"), papacy_ally="france"), ("spain", "france"))
    DIP._set_relation(gv, "spain", "france", "war")
    port = Fake(gv, dice=[3] * 40)
    st = N.outbreak_due(port)
    assert st["fight"]["def_powers"] == ["france"] and st["fight"]["att_powers"] == ["spain"]


def test_cord4_a_game_saved_with_the_phantom_battle_goes_on(tab, monkeypatch):
    dice(monkeypatch)
    gv = _peace(_sea(("tyrrhenian", "papacy"), ("tyrrhenian", "spain"), papacy_ally="france"), ("spain", "france"))
    DIP._set_relation(gv, "spain", "france", "war")
    t = tab(gv, who=None)
    for p in t.game.players:
        p.passed_current_turn = True
    t.db.commit()
    t.put(tm_winter_started_turn=4, forced_events_applied_turn=4,
          tm_resources={"turn": 4, "done": {}, "pending": {}, "started": True, "await_events": True}, **{N.SEA_WARS: [["spain", "france"]]})
    r = t.post("spain", "/tm/resources/roll", key="home:spain", opts={"plan": {}})
    assert "naval battle" not in r.text, r.text
    assert not t.log("tm_naval_outbreak")


def test_cord4_a_battle_left_unopened_behind_the_phantom_opens_when_asked(tab, monkeypatch):
    """The Winter's roll itself opens it: nobody waits for a battle he cannot see."""
    dice(monkeypatch)
    gv = _peace(_sea(("lion", "papacy"), ("lion", "spain"), ("tyrrhenian", "france"), ("tyrrhenian", "spain"), papacy_ally="france"),
                ("spain", "france"))
    DIP._set_relation(gv, "spain", "france", "war")
    t = tab(gv, who=None)
    t.put(tm_winter_started_turn=4, forced_events_applied_turn=4,
          tm_resources={"turn": 4, "done": {}, "pending": {}, "started": True, "await_events": True}, **{N.SEA_WARS: [["spain", "france"]]})
    r = t.post("spain", "/tm/resources/roll", key="home:spain", opts={"plan": {}})
    assert t.st and t.st["to"] == "tyrrhenian" and r.status_code == 400 and "still being resolved" in r.text, r.text
    t.answer_all()
    assert not t.gv.get(N.SEA_WARS) and len(t.log("tm_naval_outbreak")) == 1


# ── CORA-2: the other phases wait for that battle ────────────────────────────

def _cp(t, who, n=9):
    return [card(t, f"TM-9{who[0]}", "A card", who, ops_value=n)]


def _war_segment(tab, *more):
    ships = [("alboran", "north_africa")] * 2 + [("alboran", "france")] * 2 + list(more)
    t = tab(_peace(_sea(*ships), ("north_africa", "france")), turn=2, who=None)
    t.db.query(cm.CastleHeadlinesPhase).filter_by(game_id=t.gid).delete()
    t.db.add(cm.CastleDiplomacyPhase(game_id=t.gid, turn_number=2, status="completed"))
    t.db.commit()
    t.call("muslim", "GET", "/tm/diplomacy")
    return t


def _declare(t):
    r = t.post("muslim", "/tm/diplomacy/declare", decls=[{"by": "north_africa", "target": "france"}], pay_ids=_cp(t, "muslim"))
    assert r.status_code == 200, r.text


def test_cora2_the_next_declaration_waits_for_the_battle(tab, monkeypatch):
    dice(monkeypatch)
    t = _war_segment(tab)
    _declare(t)
    assert t.st["outbreak"] and t.st["to"] == "alboran"
    r = t.post("portugal", "/tm/diplomacy/declare", decls=[])
    assert r.status_code == 409 and "outbreak of war" in r.text and t.gv["tm_dipl"]["war"]["idx"] == 1, r.text
    # decided ahead, it waits too, and goes on by itself after the battle
    assert t.post("portugal", "/tm/plan", what="war", none=True).status_code == 200
    assert t.gv["tm_dipl"]["war"]["idx"] == 1 and t.st
    t.answer_all()
    assert t.gv["tm_dipl"]["war"]["idx"] == 2
    assert t.post("spain", "/tm/diplomacy/declare", decls=[]).status_code == 200


def test_cora2_espionage_and_the_headlines_wait_too(tab, monkeypatch):
    dice(monkeypatch)
    t = _war_segment(tab)
    esp = card(t, "TM-074", "Espionage", "muslim", ops_value=2)
    _declare(t)
    assert t.call("moderator", "POST", "/tm/diplomacy/skip").status_code == 200           # the moderator may go on
    assert t.call("muslim", "GET", "/tm/headlines").status_code == 200 and t.st
    assert t.post("muslim", "/tm/espionage/play", target="france").status_code == 409
    a, b = card(t, "TM-91", "H", "france"), card(t, "TM-92", "S", "france")
    sub = lambda: t.post("france", "/tm/headlines/submit", headline_card_instance_id=a, support_card_instance_id=b)
    assert sub().status_code == 409
    t.answer_all()
    assert t.post("muslim", "/tm/espionage/play", target="france").status_code == 200 and esp
    t.db.expire_all()


def test_cora2_the_spring_deployments_wait(tab, monkeypatch):
    dice(monkeypatch)
    t = _war_segment(tab)
    t.db.add(cm.CastleHeadlinesPhase(game_id=t.gid, turn_number=2, status="completed", current_rank=0, extra_state={}))
    t.db.commit()
    gv = copy.deepcopy(t.gv)
    DIP._set_relation(gv, "north_africa", "france", "war")
    t.put(**gv, tm_spring={"turn": 2, "stage": "troops", "idx": 3, "order": list(FOUR), "done": {}})
    skip = [{"power": p, "skip": True} for p in ("france", "catalonia")]
    # left unopened by a game saved before: the first who asks opens it
    r = t.post("france", "/tm/spring/deploy", plans=skip)
    assert r.status_code == 409 and t.st["outbreak"], r.text
    t.answer_all()
    r = t.post("france", "/tm/spring/deploy", plans=skip)
    assert r.status_code == 200, r.text


def test_cora2_the_headline_that_began_the_war_holds_the_next_until_its_battle_is_over(tab, monkeypatch):
    dice(monkeypatch)
    t = tab(_peace(_sea(("lion", "spain"), ("lion", "france")), ("spain", "france")), turn=2, who=None)
    t.db.query(cm.CastleHeadlinesPhase).filter_by(game_id=t.gid).delete()
    seat = {p.faction: p.id for p in t.game.players}
    ph = cm.CastleHeadlinesPhase(game_id=t.gid, turn_number=2, status="revealed", current_rank=3, extra_state={})
    t.db.add(ph)
    t.db.flush()
    pid = ph.id
    for rank, f in ((3, "spain"), (4, "portugal")):
        h = card(t, "TM-068", "Armagnac Rebels", f) if rank == 3 else card(t, "TM-91", "H", f)
        s = card(t, "TM-92", "S", f)
        for i in (h, s):
            t.db.get(cm.CastleGameCardInstance, i).state = "headlines_committed"
        t.db.add(cm.CastleHeadlinesSubmission(phase_id=pid, player_id=seat[f], rank=rank, headline_card_instance_id=h,
                                              support_card_instance_id=s))
    t.db.commit()
    phase = lambda: (t.db.expire_all(), t.db.get(cm.CastleHeadlinesPhase, pid))[1]
    r = t.post("spain", "/tm/headlines/play-current", notes="")
    assert r.status_code == 200, r.text
    for _ in range(4):
        if t.first != OQ.EVENT:
            break
        who = t.gv["tm_event"].get("form", {}).get("who") or OQ.first(t.gv, 2)["who"][0]
        out = {}
        for f in t.gv["tm_event"]["form"]["fields"]:
            vals = [o["value"] for o in f["options"]]
            out[f["key"]] = ["yes"] if "yes" in vals else vals[:max(f["min"], 1)]
        r = t.post(who, "/tm/event", answers=out)
        assert r.status_code == 200, r.text
    assert E.at_war(t.gv, "spain", "france") and t.st and t.st["outbreak"]
    assert phase().current_rank == 3
    assert t.post("portugal", "/tm/headlines/pick-minor-power", skip=True).status_code in (400, 409)
    t.answer_all()
    if (phase().extra_state or {}).get("waiting"):
        assert t.post("spain", "/tm/headlines/end-impulse").status_code == 200
    assert phase().current_rank == 4
    assert t.post("portugal", "/tm/headlines/pick-minor-power", skip=True).status_code == 200


# ── RBC-2: Torrential Rains against a naval transport (TM-059, 16.3) ─────────

def _rains(tab, frm, to, zone="barbary", ctype="castile", cp=8, naval="spain", war=()):
    gv = _sea((zone, naval), war=war)
    gv["tm_markers"] = [m for m in gv["tm_markers"] if not (m.get("kind") == "unit" and m.get("space") in (frm, to))]
    gv["tm_markers"] += _u(frm, ctype, 2)
    t = tab(gv, cp=cp, hands={"france": ["TM-059"]})
    r = t.move("spain", frm, to, R(ctype, 2))
    assert r.status_code == 200 and t.st and t.st["step"] == "rains", r.text
    return t


@pytest.mark.parametrize("frm, to", (("cartagena", "mallorca"), ("cartagena", "palermo")))
def test_rbc2_the_transport_the_rains_are_played_against_does_not_sail(tab, monkeypatch, frm, to):
    dice(monkeypatch)
    t = _rains(tab, frm, to, ctype="aragon", naval="spain", war=(("spain", "france"),))
    assert t.st["transport"]
    r = t.post("france", "/tm/engagement", action="card", data={"nid": "TM-059"})
    assert r.status_code == 200, r.text
    assert not t.st and t.units(frm, "aragon") == 2 and t.units(to, "aragon") == 0
    assert "naval transport is prohibited" in t.log("tm_engage_end")[-1]["result"]
    assert "Torrential Rains" in t.move("spain", frm, to, R("aragon", 2)).text


def test_rbc2_without_the_card_it_sails(tab, monkeypatch):
    dice(monkeypatch)
    t = _rains(tab, "cartagena", "mallorca", ctype="aragon", naval="spain")
    t.post("france", "/tm/engagement", action="pass", data={})
    assert not t.st and t.units("mallorca", "aragon") == 2


def test_rbc2_a_move_of_one_space_goes_on(tab, monkeypatch):
    dice(monkeypatch)
    t = _rains(tab, "cordoba", "seville")
    assert not t.st.get("transport")
    t.post("france", "/tm/engagement", action="card", data={"nid": "TM-059"})
    assert not t.st and t.units("seville", "castile") == 2


# ── CORD-2, RBC-3: the Naos and the settlement of the voyages (16.6, 16.7) ───

def _nao(nid, space, **kw):
    return dict({"kind": "nao", "id": nid, "space": space}, **kw)


def _with_naos(*naos, **extra):
    gv = _sea(**extra)
    gv["tm_markers"] = [m for m in gv["tm_markers"] if m.get("kind") != "nao"] + list(naos)
    return gv


def test_cord2_the_voyage_is_made_by_who_holds_the_nao():
    from app.castle.games.tm import events as EV
    gv = _with_naos(_nao("nao_s01", "ocean_1", boarded="portugal"), _nao("nao_p01", "ocean_1", boarded="spain"), _nao("nao_p11", "built_naos"))
    assert EV._voyage_naos(gv, "spain") == ["nao_p01"]
    assert sorted(EV._voyage_naos(gv, "portugal")) == ["nao_p11", "nao_s01"]


def test_rbc3_the_events_settlement_is_the_zones_one_of_the_impulse():
    from app.castle.games.tm import events as EV, founding as FD
    from tests.test_rules_tm_events import FakeCols
    gv = _with_naos(_nao("nao_p01", "ocean_7", boarded="spain"), _nao("nao_s11", "ocean_7"))
    gv["colonies"] = {c: {"owner": "none", "ocean": "ocean_7", "resource_id": None} for c in ("hispaniola", "cuba")}
    port = FakeCols(dict(gv, tm_vp={"store": {}, "flags": {}}), dice=[1] * 9)
    turn = port.turn()
    port.save_gv(dict(port.gv(), tm_impulse={"turn": turn, "n": 3, "log": []}))
    begin, finish = EV._voyage_begin("TM-121")
    p = begin(port, "spain")
    finish(port, "spain", {"form": p.get("form") or p}, {"nao": "nao_p01", "spot": "hispaniola"})
    gv = port.gv()
    assert gv["colonies"]["hispaniola"]["owner"] == "spain"
    assert not FD.nao_at(gv, "nao_p01").get("boarded")                 # eliminated: the capture is over
    once = next(r for r in FD.requirements(gv, turn, "spain", "nao_s11", "cuba") if r["code"] == "once")
    assert not once["ok"]
    gv = dict(gv, tm_impulse={"turn": turn, "n": 4, "log": []})
    assert "once" not in [r["code"] for r in FD.requirements(gv, turn, "spain", "nao_s11", "cuba") if not r["ok"]]
    assert gv[FD.KEY]["voyage"] == {"ocean_7": "spain"}


# ── CORD-3: one of the two Naos of the map makes room for a third (17.4) ─────

def _off(t, who, frm, nid):
    return t.move(who, frm, "turn_track", {"item": {"kind": "nao", "id": nid}})


def test_cord3_a_player_removes_a_nao_to_sail_another(tab, monkeypatch):
    dice(monkeypatch)
    ship = {"item": {"kind": "nao", "id": "nao_s12"}}
    t = tab(_with_naos(_nao("nao_s01", "ocean_2", damaged=True), _nao("nao_s11", "ocean_1"), _nao("nao_s12", "built_naos"),
                       _nao("nao_p01", "ocean_1"), {"kind": "control", "space": "ocean_1", "power": "spain", "shape": "hex"}))
    r = t.move("spain", "built_naos", "ocean_1", ship)
    assert r.status_code == 400 and "first remove one of yours" in r.text
    assert _off(t, "spain", "ocean_1", "nao_p01").status_code == 403
    assert _off(t, "spain", "built_naos", "nao_s12").status_code == 400
    r = _off(t, "spain", "ocean_2", "nao_s01")
    assert r.status_code == 200, r.text
    m = next(m for m in t.gv["tm_markers"] if m.get("id") == "nao_s01")
    assert m["space"] == "turn_track" and not m.get("damaged") and t.spent() == 0
    assert "Turn Track" in t.log("tm_move")[-1]["text"]
    assert _off(t, "spain", "ocean_1", "nao_s11").status_code == 400                     # one is enough
    r = t.move("spain", "built_naos", "ocean_1", ship)
    assert r.status_code == 200, r.text
    assert next(m for m in t.gv["tm_markers"] if m.get("id") == "nao_s12")["space"] == "ocean_1"


def test_cord3_only_in_his_impulse_and_with_a_nao_to_sail(tab):
    t = tab(_with_naos(_nao("nao_s01", "ocean_2"), _nao("nao_s11", "ocean_1")))
    assert "Built Naos box" in _off(t, "spain", "ocean_2", "nao_s01").text
    t = tab(_with_naos(_nao("nao_s01", "ocean_2"), _nao("nao_s11", "ocean_1"), _nao("nao_s12", "built_naos")), who="france")
    assert _off(t, "spain", "ocean_2", "nao_s01").status_code == 400
    assert next(m for m in t.gv["tm_markers"] if m.get("id") == "nao_s01")["space"] == "ocean_2"


# ── RBC-1: Seville among the ports the piracy dice count (2.4, 16.4, 16.8) ───

@pytest.mark.parametrize("jerez, ports", (("beltranejos", ["palos"]), ("castile", ["jerez", "palos", "seville"]), ("nasrid", ["palos", "seville"])))
def test_rbc1_seville_counts_only_with_jerez(jerez, ports):
    from app.castle.games.tm import piracy as P
    gv = _sea(ctrl={"jerez": jerez, "gibraltar": "nasrid", "palos": "castile", "seville": "castile"})
    assert P.connected_ports(gv, 1, "cadiz", "spain", ["nasrid"]) == sorted(ports)


# ── RBC-5: a squadron lost to the Plague waits on the Turn Track (17.3) ──────

def _at(gv, sid, power, unit="ns"):
    return sum(int(m.get("v") or 1) for m in gv["tm_markers"] if m.get("kind") == "unit" and m.get("space") == sid
               and m.get("ctype", "").startswith(f"{power}.{unit}"))


PLAGUE = {"kind": "status", "type": "plague", "space": "lisbon"}


def test_rbc5_the_squadron_lost_on_leaving_goes_to_the_turn_track(tab, monkeypatch):
    gv = _sea(*[("lisbon", "portugal")] * 3)
    gv["tm_markers"].append(PLAGUE)
    t = tab(gv, who="portugal")
    dice(monkeypatch, 1, 1, 6)
    r = t.move("portugal", "lisbon", "portuguese", R("portugal", 3, "ns|S"))
    assert r.status_code == 200, r.text
    assert _at(t.gv, "turn_track", "portugal") == 2 and _at(t.gv, "portuguese", "portugal") == 1


def test_rbc5_the_land_units_go_back_to_the_pool():
    from app.castle.games.tm import plague as PL
    gv = _sea(("lisbon", "portugal"))
    gv["tm_markers"] = [m for m in gv["tm_markers"] if m.get("space") != "lisbon" or m.get("ctype") == "portugal.ns"] + _u("lisbon", "portugal", 2)
    out, _extra = PL.eliminate(gv, "lisbon", [{"cls": "portugal|inf|R", "n": 1}, {"cls": "portugal|ns|S", "n": 1}])
    assert _at(out, "lisbon", "portugal", "inf") == 1 and _at(out, "turn_track", "portugal", "inf") == 0
    assert _at(out, "lisbon", "portugal") == 0 and _at(out, "turn_track", "portugal") == 1


def test_rbc5_nor_is_the_escort_built_again_that_turn():
    from app.castle.games.tm import actions as A
    gv = _sea(*[("lisbon", "portugal")] * 2)
    gv["tm_markers"] = [m for m in gv["tm_markers"] if m.get("kind") != "leader"] + [PLAGUE, {"kind": "control", "space": "ocean_1", "power": "portugal", "shape": "hex"}]
    opt = next(o["value"] for o in A.send_escort_choices(gv, 4, "portugal") if o["value"].startswith("lisbon|portugal|ocean_1"))
    gv2, rep = A.execute(gv, 4, "portugal", "send_escort", opt, die=lambda why: 1)[:2]
    assert _at(gv2, "turn_track", "portugal") == 1 and _at(gv2, "lisbon", "portugal") == 1 and _at(gv2, "ocean_1", "portugal") == 0


# ── RBA-1: a naval leader without ships leaves the map (5.1) ─────────────────

BERNAT = {"kind": "leader", "id": "bernat"}


def _leader(gv, lid, space):
    gv["tm_markers"] = [m for m in gv["tm_markers"] if m.get("id") != lid] + [{"kind": "leader", "id": lid, "space": space}]
    return gv


@pytest.mark.parametrize("lent, where", ((2, "turn_track"), (1, "denia")))
def test_rba1_lending_the_last_squadron_takes_the_leader_off(lent, where):
    from app.castle.games.tm import deals as TD
    from tests.test_rules_tm_deals import Port
    gv = _peace(_leader(_sea(("denia", "spain"), ("denia", "spain")), "bernat", "denia"), ("spain", "france"))
    DIP._set_relation(gv, "spain", "france", "allied")
    port, logged = Port(gv), []
    port.log = lambda kind, data: logged.append(kind)
    TD.apply(port, "spain", "france", [{"kind": "loan", "from": "spain", "to": "france", "space": "denia", "n": lent}])
    assert next(m for m in port._gv["tm_markers"] if m.get("id") == "bernat")["space"] == where
    assert "alone" not in port._gv[TD.KEY] and ("tm_naval_leader_alone" in logged) == (lent == 2)


@pytest.mark.parametrize("ships, where", ((1, "turn_track"), (2, "alboran")))
def test_rba1_so_does_the_boarding_of_his_last_squadron(ships, where):
    from app.castle.games.tm import events as EV
    from tests.test_rules_tm_events import FakeHands, _play
    gv = _leader(_sea(*[("alboran", "spain")] * ships, ("alboran", "north_africa")), "bernat", "alboran")
    port = FakeHands(gv)
    p = _play(port, "TM-049", "muslim")
    EV.answer(port, "muslim", {"target": next(o["value"] for o in p["form"]["fields"][0]["options"] if o["value"].startswith("ns|alboran"))})
    assert next(m for m in port._gv["tm_markers"] if m.get("id") == "bernat")["space"] == where


# ── RBB-3: no port in Unrest to avoid battle or retreat to (12.4) ────────────

def test_rbb3_ships_do_not_withdraw_to_a_port_in_unrest():
    gv = _sea(("alboran", "portugal"), ("alboran", "spain"), war=(("spain", "portugal"),))
    both = lambda g: (N.avoid_destinations(g, 4, "alboran", "portugal", ["portugal"]),
                      N.retreat_destinations(g, 4, "alboran", ["portugal"], "portugal", False))
    assert all("ceuta" in x for x in both(gv))
    gv["tm_markers"].append({"kind": "status", "type": "unrest", "space": "ceuta"})
    assert all(x and "ceuta" not in x for x in both(gv))

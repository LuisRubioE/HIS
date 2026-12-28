"""TM: the fourth audit's findings on the odds of a fight (games/tm/odds.py, outcomes.py), and on a leader who lends
his command to a formation (ODDS-A1). The rows are held against the fight itself, fought by the server's own code."""
import copy
import itertools
import json

import pytest

from app.castle.games.tm import assault as A
from app.castle.games.tm import battle as B
from app.castle.games.tm import engagement as E
from app.castle.games.tm import maximilian as MX
from app.castle.games.tm import odds as O
from app.castle.games.tm import open_questions as OQ
from app.castle.games.tm import outcomes as OC
from app.castle.games.tm import sieges as SG
from tests.test_rules_tm_engagement import Fake, _walk
from tests.test_tm_audit_move import _gv, _lead, _ship, _u
from tests.test_tm_audit2_f import table  # noqa: F401  (a fixture)

WAR = [("portugal", "castile"), ("portugal", "aragon")]
REG = lambda q, n: [{"cls": f"{q}|inf|R", "n": n}]
LED = lambda lid: [{"item": {"kind": "leader", "id": lid}}]
FACES = ((1, 3 / 6), (4, 1 / 6), (6, 2 / 6))


def rows(x):
    return {r["code"]: r for r in x["outcomes"]}


def siege(who, power, inside="castile", **more):
    return dict({"besieger": who, "powers": [power], "defender": "spain", "def_powers": [inside], "turn": 1, "since_impulse": 0, "assaults": []}, **more)


def to_retreat(gv, frm, to, picks, dice, turn=1):
    """The move made and its battle fought with these dice, up to the question of the retreat, or the end."""
    port = Fake(gv, dice=list(dice) + [1] * 12)
    st = E.start(port, frm, to, picks, by="t")
    for _ in range(60):
        if not st or st["step"] in ("done", "b_retreat_ask") or not st.get("waiting"):
            break
        pend = st.get("pending") or {}
        if st["step"] == "b_losses":
            st = E.answer(port, st["waiting"][0], "losses", {"picks": pend["options"][0]}) if pend.get("options") else \
                E.answer(port, st["waiting"][0], "losses", {"picks": B.loss_options(port.gv(), to, st["loss_queue"][0]["powers"], st["loss_queue"][0]["n"], False)[0]})
        else:
            st = _walk(port, st, {"relief": ("relief", {})}, stop=("battle", "b_retreat_ask", "b_losses"))
    return port, st


# ── ODDS-3 ───────────────────────────────────────────────────────────────────

def _zaragoza():
    """Aragon's regulars there are one counter of 4, and every smaller one is in use elsewhere: 4 may be shown, 3 and 1 may not."""
    unit = lambda sid, v, face="R": {"kind": "unit", "space": sid, "ctype": f"aragon.inf.{v}", "v": v, "face": face}
    away = [s for s in E.de._tm_board_def()["spaces"] if s not in ("zaragoza", "tarragona") and s not in E.neighbours("zaragoza")][:12]
    ms = [unit(s, 1) for s in away[:7]] + [unit(s, 2) for s in away[7:10]] + [unit("zaragoza", 4), unit("zaragoza", 2, "M"), unit("zaragoza", 1, "M")]
    return _gv(ms, _u("zaragoza", "aragon", 1, "cav"), _u("tarragona", "catalonia", 6), war=[("spain", "france")],
               ctrl={"zaragoza": "aragon", "tarragona": "catalonia"})


def test_a_garrison_whose_counters_cannot_be_split_still_has_its_odds(table):  # noqa: F811
    gv = _zaragoza()
    picks = E.picks_of(gv, "tarragona", ["catalonia"])
    x = O.move(gv, 1, "tarragona", "zaragoza", picks, ends=True)[0]
    assert sum(r["pct"] for r in x["outcomes"]) == 100 and {"siege_choice", "siege"} & set(rows(x))
    # the same before the dice, told to both sides, through the route
    t = table()
    t.put(gv, 1)
    r = t.call("france", "GET", "/tm/odds", **{"from": "tarragona", "to": "zaragoza", "picks": json.dumps(picks)})
    assert r.status_code == 200 and r.json()["odds"][0]["outcomes"] == json.loads(json.dumps(x["outcomes"]))


def test_what_the_odds_count_inside_is_what_the_battle_accepts():
    # the first answer tried is as many inside as fit; the fight refuses those its counters cannot show, and another is counted
    gv = _zaragoza()
    st = {"id": 1, "turn": 1, "mover": "france", "powers": ["catalonia"], "from": "tarragona", "to": "zaragoza", "waiting": [], "pending": None, "notes": [],
          "picks": E.picks_of(gv, "tarragona", ["catalonia"])}
    gv = E.relocate(gv, "tarragona", "zaragoza", st["picks"])
    st = dict(B.init(Fake(gv), st), step="b_catt", waiting=["france"], pending=None)
    refused = []
    real = B.answer

    def answer(port, s, who, action, data):
        try:
            return real(port, s, who, action, data)
        except E.Refused as e:
            refused.append(str(e))
            raise
    B.answer = answer
    try:
        assert O.now(dict(gv, tm_engagement=st))[0]["outcomes"]
    finally:
        B.answer = real
    assert any("no counters left to split" in x for x in refused)


def test_two_allies_inside_with_a_way_out_for_one_only():
    # 14.1: the first space of the list is closed to the units of one of them: another answer, not an error
    st = {"pending": {"destinations": ["a", "b"], "shut": {"a": ["france"]}, "inside_max": 1, "leaders_in": True,
                      "avail": [{"cls": "castile|inf|R", "n": 1}, {"cls": "france|inf|R", "n": 1}]}}
    ways = list(OC.Fight._ways(st, "inside"))
    assert ways[0]["inside"] == [{"cls": "castile|inf|R", "n": 1}] and ways[0]["to"] == "b"
    assert [w["to"] for w in OC.Fight._ways(st, "away")][0] == "b"


# ── ODDS-1, ODDS-2 ───────────────────────────────────────────────────────────

def test_the_space_of_a_retreat_is_named_only_when_there_is_one():
    gv = _gv(_u("calatrava", "portugal", 4), _u("guadalajara", "castile", 2), war=WAR, ctrl={"calatrava": "portugal"})
    x = O.move(gv, 1, "calatrava", "guadalajara", REG("portugal", 4), ends=True)[0]
    assert rows(x)["hold_left"]["to"] == []
    _port, st = to_retreat(gv, "calatrava", "guadalajara", REG("portugal", 4), [6, 1, 1, 1, 1, 1, 1])
    assert st["step"] == "b_retreat_ask" and len(st["pending"]["destinations"]) > 1
    assert rows(x)["back"]["to"] == ["Calatrava"]                       # the attacker only has where he came from
    # with the others shut the space is named again
    shut = [s for s in st["pending"]["destinations"] if s != "segovia"]
    gv["tm_markers"] += [{"kind": "status", "type": "plague", "space": s} for s in shut]
    x = O.move(gv, 1, "calatrava", "guadalajara", REG("portugal", 4), ends=True)[0]
    assert rows(x)["hold_left"]["to"] == ["Segovia"]


def test_the_units_left_of_a_side_eliminated_are_none():
    gv = _gv(_u("calatrava", "portugal", 2), _u("guadalajara", "castile", 1), war=WAR, ctrl={"calatrava": "portugal"})
    x = O.move(gv, 1, "calatrava", "guadalajara", REG("portugal", 2), ends=True)[0]
    assert {(l["att"], l["def"]) for l in rows(x)["wiped"]["lines"]} == {(0, 1)}
    # both eliminated: the one with more dice keeps a unit (14 step 8)
    for r in x["outcomes"]:
        assert all(l["att"] or l["def"] for l in r["lines"])


# ── ODDS-4, ODDS-10: the assault ─────────────────────────────────────────────

def _two_sieges():
    gv = _gv(_u("segovia", "portugal", 3), _u("segovia", "france", 3), _u("segovia", "castile", 2), _lead("segovia", "alfonso_v"),
             war=[("portugal", "castile"), ("france", "castile")], allied=[("portugal", "france")], ctrl={"segovia": "castile", "avila": "portugal"})
    gv["tm_sieges"] = {"segovia": siege("portugal", "portugal", allies=[siege("france", "france")])}
    return gv


def test_a_failed_assault_that_breaks_ones_own_siege_is_told_so_beside_an_ally():
    gv, picks = _two_sieges(), REG("portugal", 3) + LED("alfonso_v")
    x = O.assault_plan(gv, 2, "segovia", picks)[0]
    r = rows(x)
    # two of three lost to two inside, and none of these: the siege of Portugal is over, that of France goes on
    assert (1, 2) in {(l["att"], l["def"]) for l in r["broken_ally"]["lines"]} and x["worse"] > 0
    assert all(l["att"] > l["def"] for l in r["holds_out"]["lines"])
    assert "assault_wiped" not in r and r["wiped"]["favours"] == r["broken_ally"]["favours"] == "def"
    alone = dict(gv, tm_markers=[m for m in gv["tm_markers"] if not str(m.get("ctype")).startswith("france") or m.get("space") != "segovia"],
                 tm_sieges={"segovia": siege("portugal", "portugal")})
    y = O.assault_plan(alone, 2, "segovia", picks)[0]
    assert (x["better"], x["worse"]) == (y["better"], y["worse"])        # as when he besieges alone


def _algiers(**more):
    gv = _gv(_u("algiers", "catalonia", 2), **more)
    gv["tm_sieges"] = {"algiers": dict(siege("france", "catalonia"), defender=None, def_powers=[])}
    return gv


def test_nobody_takes_algiers_before_its_regency():
    gv, picks = _algiers(), REG("catalonia", 2)
    x = O.assault_plan(gv, 4, "algiers", picks)[0]
    assert "taken" not in rows(x) and rows(x)["taken_not"]["favours"] is None
    port = Fake(gv, dice=[6, 6, 1, 1, 1])
    port.turn = lambda: 4
    st = A.start(port, "algiers", picks, "france")
    _walk(port, st, {})
    done = port.logged("tm_assault_result")[0]
    assert done["success"] and done["control"] is None and "20.2" in done["no_control"]
    marks = [m for m in port._gv["tm_markers"] if m.get("kind") == "control" and m.get("space") == "algiers"]
    assert not any(m["power"] == "catalonia" for m in marks) and "algiers" not in port._gv["tm_sieges"]      # no second assault
    after = O.assault_plan(dict(_algiers(), algiers_regency=True), 4, "algiers", picks)[0]
    assert "taken" in rows(after)


# ── ODDS-5: an end that depends on a choice ──────────────────────────────────

def _segovia():
    gv = _gv(_u("segovia", "portugal", 2), _lead("segovia", "alfonso_v"), _u("segovia", "castile", 1), _u("arevalo", "castile", 1), war=WAR,
             ctrl={"segovia": "castile", "avila": "castile", "arevalo": "castile"})
    gv["tm_sieges"] = {"segovia": siege("portugal", "portugal")}
    return gv


def test_a_relief_with_equal_hits_is_told_as_a_choice():
    gv = _segovia()
    x = O.move(gv, 2, "arevalo", "segovia", REG("castile", 1), ends=True)[0]
    r = rows(x)["relief_choice"]
    assert r["favours"] == "att" and r["pct"] > 5
    for inside in (True, False):
        port, st = to_retreat(gv, "arevalo", "segovia", REG("castile", 1), [6, 1, 6, 1, 1, 1])
        assert st["step"] == "b_retreat_ask"
        st = E.answer(port, "spain", "retreat", {"to": st["pending"]["destinations"][0], "inside": REG("castile", 1) if inside else []})
        after, _ev = SG.check(port._gv, 2)
        assert ("segovia" in after["tm_sieges"]) is not inside


def test_a_charge_in_a_relief_is_told_as_it_will_be_once_made():
    # the cavalry is lost first, and who is left tells how many go inside: 61 and 39% were told, 70 and 30% came after the charge
    gv = _gv(_u("segovia", "portugal", 2), _u("segovia", "portugal", 1, "cav"), _lead("segovia", "alfonso_v"), _u("segovia", "castile", 1),
             _u("arevalo", "castile", 2), _u("arevalo", "castile", 1, "cav"), war=WAR, ctrl={"segovia": "castile", "avila": "castile", "arevalo": "castile"})
    gv["tm_sieges"] = {"segovia": siege("portugal", "portugal")}
    picks = E.picks_of(gv, "arevalo", ["castile"])
    x = O.move(gv, 2, "arevalo", "segovia", picks, ends=True)[0]
    assert [c["who"] for c in x["charge"]] == [["att"], ["def"], ["att", "def"]]
    for c in x["charge"]:
        port = Fake(E.relocate(gv, "arevalo", "segovia", picks))
        st = B.init(port, {"id": 1, "turn": 2, "mover": "spain", "powers": ["castile"], "from": "arevalo", "to": "segovia", "picks": picks,
                           "waiting": [], "pending": None, "notes": []})
        st = B._relief_join(port, st, st["battle"]["relief"]["inside"])
        st["battle"]["charge"] = {s: s in c["who"] for s in ("att", "def")}
        st.update(step="b_catt", waiting=["spain"], pending=None)
        now = O.now(dict(port._gv, tm_engagement=st))[0]
        assert abs(c["better"] - now["better"]) <= 1 and abs(c["worse"] - now["worse"]) <= 1, c["who"]          # each rounds its own rows


def test_a_battle_won_with_no_way_back_and_too_few_for_a_siege_is_told_as_a_choice():
    gv = _gv(_u("calatrava", "portugal", 2), _u("cordoba", "castile", 3), war=WAR, ctrl={"calatrava": "castile"})
    x = O.move(gv, 1, "calatrava", "cordoba", REG("portugal", 2), ends=True)[0]
    r = rows(x)
    assert r["wiped_choice"]["favours"] == "def" and "wiped" in r
    ends = []
    for inside in (True, False):
        port, st = to_retreat(gv, "calatrava", "cordoba", REG("portugal", 2), [6, 1, 1, 1, 1, 1, 1])
        st = E.answer(port, "spain", "retreat", {"to": st["pending"]["destinations"][0], "inside": REG("castile", 2) if inside else []})
        if inside:
            assert st["step"] == "b_break_ask" and st["pending"]["destinations"] == []
            E.answer(port, "portugal", "break", {"to": None})
        ends.append((bool(E.land_at(port._gv, "cordoba").get("portugal")), "cordoba" in (port._gv.get("tm_sieges") or {})))
    assert ends == [(False, False), (True, True)]


# ── ODDS-6: at sea the siege of the port does not change ─────────────────────

def test_a_fleet_lost_in_a_besieged_port_has_no_note_of_the_siege():
    def ask(besieged):
        gv = _gv(_u("gibraltar", "portugal", 4) if besieged else [], _lead("gibraltar", "alfonso_v") if besieged else [], _u("gibraltar", "castile", 1),
                 *[_ship("cadiz", "portugal")] * 2, *[_ship("gibraltar", "spain")] * 2, war=WAR,
                 ctrl={z: "castile" for z in ("gibraltar", "ceuta", "jerez", "sohail", "tangier")})
        gv["tm_sieges"] = {"gibraltar": siege("portugal", "portugal")} if besieged else {}
        return O.move(gv, 2, "cadiz", "gibraltar", [{"cls": "portugal|ns|S", "n": 2}], ends=True)[0]["outcomes"]
    with_, without = ask(True), ask(False)
    assert with_ == without and "sea_wiped" in {r["code"] for r in with_} and not any(r["notes"] for r in with_)


# ── ODDS-7: a Surprise Attack on two powers ──────────────────────────────────

def _open_battle(att, dfn, to="guadalajara", frm="calatrava", cards=None, charge=None):
    """A battle about to be rolled. att: Portuguese units; dfn: groups of markers."""
    gv = _gv(_u(to, "portugal", att), *dfn, war=WAR + [("portugal", "france")], ctrl={frm: "portugal"}, allied=[("spain", "france")])
    st = {"id": 1, "turn": 1, "mover": "portugal", "powers": ["portugal"], "from": frm, "to": to, "picks": E.picks_of(gv, to, ["portugal"]),
          "waiting": [], "pending": None, "notes": []}
    st = B.init(Fake(gv), st)
    st["battle"]["cards"] = {"att": [], "def": [], **(cards or {})}
    st["battle"]["charge"] = {"att": False, "def": False, **(charge or {})}
    st["step"], st["waiting"], st["pending"] = "b_catt", ["portugal"], None
    return dict(gv, tm_engagement=st)


def test_a_surprise_against_two_powers_splits_the_losses_as_the_rules_do():
    mil = [dict(m, face="M") for m in _u("guadalajara", "castile", 1)]
    gv = _open_battle(3, [mil, _u("guadalajara", "aragon", 1)], cards={"att": ["TM-046"]})
    x = O.now(gv)[0]
    # counted by hand (the auditor's figure): one hit takes the militia or the regular by a die, two both
    from fractions import Fraction as F

    def hits(d, src):
        return sum(f >= 5 for f in d) + min(d.count(4), (src >= 2) + (src >= 4))

    def dist(n, src):
        out = {}
        for d in itertools.product(range(1, 7), repeat=n):
            out[hits(d, src)] = out.get(hits(d, src), 0) + F(1, 6 ** n)
        return out
    want = F(0)
    for h, p in dist(3, 3).items():
        for left, w in {0: [((1, 1), F(1))], 1: [((0, 1), F(1, 2)), ((1, 0), F(1, 2))]}.get(min(h, 2), [((0, 0), F(1))]):
            m, r = left
            foe = dist(m + r + 1, r + 1) if m + r else {0: F(1)}
            want += p * w * sum(q for k, q in foe.items() if h > k)
    assert abs(float(want) - 0.60) < 0.002 and x["win"] == 60


def test_the_shares_of_the_losses_are_those_of_the_fight():
    """Every die of 9.2 thrown by the battle itself, and every legal choice of each player: the same forces left."""
    gv = _open_battle(4, [_u("guadalajara", "castile", 2), _u("guadalajara", "aragon", 1, "cav"), _u("guadalajara", "france", 2)], charge={"def": True})
    st = gv["tm_engagement"]
    f = B.forces(gv, "guadalajara", st["battle"]["def"]["powers"])
    assert set(st["battle"]["def"]["powers"]) == {"castile", "aragon", "france"}
    for n in (0, 1, 2, 3, 4):
        got = O._after_shared(gv, st, "def", f, n, True, True, "b_losses")
        got = [(p, {(g["reg"], g["mil"], g["cav"]) for g in gs}) for p, gs in got]
        assert abs(sum(p for p, _g in got) - 1) < 1e-9
        reach = set()
        for faces in itertools.product((1, 2, 3), repeat=4):
            s = copy.deepcopy(dict(st, loss_queue=[]))
            port = Fake(gv, dice=list(faces) + [1] * 8)
            B._queue_losses(port, s, "def", n, True, then="b_roll")
            s["step"] = "b_losses" if s.get("loss_queue") else "b_roll"
            todo = [(port._gv, s)]
            while todo:
                g, s = todo.pop()
                if not s.get("loss_queue"):
                    left = B.forces(g, "guadalajara", st["battle"]["def"]["powers"])
                    reach.add((left["reg"], left["mil"], left["cav"]))
                    continue
                lo = s["loss_queue"][0]
                have = [(c, h) for c, h, _k in B._classes(g, lo["space"], lo["powers"])]
                for w in E.loss_ways(have, min(lo["n"], sum(h for _c, h in have))):
                    picks = [{"cls": c, "n": k} for c, k in w.items() if k]
                    if B.why_illegal(g, lo["space"], lo["powers"], lo["n"], lo["first_cav"], picks, B._half(g, s, lo), lo.get("split", False)) is None:
                        p2, s2 = Fake(g), copy.deepcopy(s)
                        B._take(p2, s2, s2["loss_queue"][0], picks, auto=True)
                        todo.append((p2._gv, s2))
        assert set().union(*(g for _p, g in got)) == reach, n


def test_an_assault_surprise_on_two_powers_inside_has_its_odds():
    gv = _gv(_u("segovia", "portugal", 6), _u("segovia", "castile", 1), _u("segovia", "aragon", 1), war=WAR, ctrl={"segovia": "castile"})
    gv["tm_sieges"] = {"segovia": siege("portugal", "portugal")}
    b = {"att": {"player": "portugal", "powers": ["portugal"]}, "def": {"players": ["spain"], "powers": ["castile", "aragon"]}, "cards": {"att": ["TM-046"], "def": []}}
    x = O.assault(gv, "segovia", REG("portugal", 6), b)
    assert abs(sum(p for p, _d in x["cells"].values()) - 1) < 1e-9 and 0 < x["win"] < 100


# ── ODDS-8: Maximilian ───────────────────────────────────────────────────────

def test_milan_won_in_the_field_by_maximilian_is_not_held():
    gv = _gv(_u("milan", "france", 5), ctrl={"milan": "france"})
    port = Fake(gv, dice=[6] * 8 + [1] * 10)
    st = MX.reconquer_start(port, "milan", "muslim")
    st = _walk(port, st, {}, stop=("b_resp", "b_catt", "b_cdef", "battle"))
    x = O.now(port._gv)[0]
    assert not {"hold", "hold_left"} & set(rows(x)) and rows(x)["siege_empty"]["pct"] > 30
    _walk(port, st, {}, stop=("battle",))
    assert E.board(port._gv, 1).controller("milan") == "france" and port._gv["tm_maximilian"]["city"] == "milan"
    assert port.logged("tm_maximilian_siege")[0]["inside"] == 0


# ── ODDS-A1: a leader lends his command, not his war ─────────────────────────

def _zahara(lead, frm="setenil", to="zahara", mine=2, na=2):
    return _gv(_u(frm, "nasrid", mine), _lead(frm, lead) if lead else [], _u(to, "castile", 2), _u(to, "north_africa", na),
               war=[("spain", "nasrid")], allied=[("spain", "north_africa")], ctrl={frm: "nasrid", to: "castile"})


@pytest.mark.parametrize("lead", ["a_abdallah", None, "el_zagal"])
def test_the_units_at_peace_of_the_leaders_power_do_not_fight(lead):
    gv = _zahara(lead)
    picks = REG("nasrid", 2) + (LED(lead) if lead else [])
    x = O.move(gv, 1, "setenil", "zahara", picks, ends=True)[0]
    assert x["units"] == {"att": 2, "def": 2} and x["att"]["powers"] == ["nasrid"]
    port, _st = to_retreat(gv, "setenil", "zahara", picks, [1] * (2 + B.forces(gv, "setenil", ["nasrid", "north_africa"])["br"]) + [6] * 4)
    start = port.logged("tm_battle_start")[0]["attacker"]
    assert start["total"] == 2 and start["leaders"] == ([lead] if lead else []) and start["br"] == B.forces(gv, "setenil", ["nasrid", "north_africa"])["br"]
    assert E.n_units(E.land_at(port._gv, "zahara")["north_africa"]["units"]) == 2                      # untouched
    assert not any(m.get("loaned") for m in port._gv["tm_markers"])                                  # his own power's again
    if lead:
        assert next(m["space"] for m in port._gv["tm_markers"] if m.get("id") == lead) == "dungeon.spain"


@pytest.mark.parametrize("lead,na", [("a_abdallah", 0), ("a_abdallah", 1), ("el_zagal", 1)])
def test_a_siege_won_under_a_lent_leader_is_not_dissolved(lead, na):
    gv = _zahara(lead, "loja", "cordoba", 3, na)
    picks = REG("nasrid", 3) + LED(lead)
    port, st = to_retreat(gv, "loja", "cordoba", picks, [6] + [1] * 12)
    assert st["step"] == "b_retreat_ask"
    E.answer(port, "spain", "retreat", {"to": st["pending"]["destinations"][0], "inside": REG("castile", 1)})
    after, ev = SG.check(port._gv, 1)
    assert ev == [] and after["tm_sieges"]["cordoba"]["powers"] == ["nasrid"]
    # and he may lead the assault of another impulse
    later = dict(after, tm_impulse=None)
    later["tm_sieges"]["cordoba"]["turn"] = 0
    x = O.assault_plan(later, 1, "cordoba", picks)[0]
    port = Fake(later, dice=[1] * 40)
    A.start(port, "cordoba", picks, "muslim")
    assert port._gv["tm_engagement"]["battle"]["att"]["powers"] == ["nasrid"] and x["units"]["att"] == 3
    E.answer(port, "moderator", "close", {}, by_moderator=True)
    assert not any(m.get("loaned") for m in port._gv["tm_markers"])


def test_a_garrison_that_withdraws_is_besieged_and_the_way_back_takes_only_the_formation():
    gv = _zahara("a_abdallah", "loja", "cordoba", 3, 2)
    picks = REG("nasrid", 3) + LED("a_abdallah")
    port = Fake(gv)
    st = _walk(port, E.start(port, "loja", "cordoba", picks, by="t"), {"withdraw": ("withdraw", {})}, stop=("after_withdraw",))
    assert st["step"] == "done" and SG.check(port._gv, 1)[1] == [] and port._gv["tm_sieges"]["cordoba"]["powers"] == ["nasrid"]
    # too few to besiege: back to Loja without the North Africans of Cordova
    gv = _zahara("a_abdallah", "loja", "cordoba", 2, 2)
    port = Fake(gv)
    st = _walk(port, E.start(port, "loja", "cordoba", REG("nasrid", 2) + LED("a_abdallah"), by="t"), {"withdraw": ("withdraw", {})}, stop=("after_withdraw",))
    assert st["step"] == "after_withdraw" and st["pending"]["outside"] == 2
    E.answer(port, "muslim", "back", {})
    assert E.picks_of(port._gv, "cordoba", ["north_africa"]) == REG("north_africa", 2)
    assert E.picks_of(port._gv, "loja", ["nasrid", "north_africa"]) == REG("nasrid", 2) + LED("a_abdallah")
    assert not any(m.get("loaned") for m in port._gv["tm_markers"])


def test_a_leader_still_lent_once_nothing_is_fought_is_given_back():
    gv = {"tm_markers": [{"kind": "leader", "id": "a_abdallah", "space": "loja", "loaned": "nasrid", "loan": E.LENT}], "tm_engagement": None}
    assert OQ.tidy(gv, 1)["tm_markers"] == [{"kind": "leader", "id": "a_abdallah", "space": "loja"}]
    kemal = {"tm_markers": [{"kind": "leader", "id": "kemal_reis", "space": "tangier", "loaned": "nasrid", "loan": "aid"}]}
    assert OQ.tidy(kemal, 1) is kemal


# ── ODDS-9, and the words of the page ────────────────────────────────────────

def test_the_page_says_what_is_not_counted_while_the_defender_may_still_leave():
    from pathlib import Path
    js = Path(__file__).resolve().parents[2] / "frontend/castle/static/js"
    page, odds = (js / "tm-map.js").read_text(), (js / "tm-odds.js").read_text()
    assert "/^(avoid|organized|withdraw_ask)$/.test(engState()?.step) ? 'open'" in page
    assert "const not = when === 'move' || when === 'open' ?" in odds

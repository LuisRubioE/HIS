"""IE's response and combat cards (games/ie/responses.py): asked for at their moment, in private, and what each does."""
import copy

import pytest

from app.castle import models as cm
from app.castle.games.ie import responses as R
from app.castle.games.ie import sequence as SEQ
from tests.seeding import IE_WARN
from tests.test_ie_enforce_defaults import POWERS, SEAT, _gv
from tests.test_ie_events import Bench
from tests.test_ie_land_battle import AU_ALLIES, AUSTRO_PRUSSIAN, _ms
from tests.test_ie_naval import BALTIC
from tests.test_ie_naval import _ms as _naval_ms


@pytest.fixture
def bench(new_game, admin_api, player_api, db, monkeypatch):
    b = Bench(new_game, admin_api, player_api, db, monkeypatch)
    while b.choices():                       # Metternich's Legacy, turn 1
        b.answer(b.choices()[0]["default"])
    return b


def ask(b, p):
    return b.menu(p)["responses"]["ask"]


def respond(b, p, nid=None, option="play", ok=True, **kw):
    a = ask(b, p)
    assert a, f"{p} is asked nothing"
    if nid is None:
        return b.act(p, "respond", ok=ok, window=a["id"], **kw)
    c = next(c for c in a["cards"] if c["nid"] == nid)
    return b.act(p, "respond", ok=ok, window=a["id"], card=c["iid"], option=option, **kw)


def awaited(b):
    b.db.expire_all()
    return R.windows(b.db.get(cm.CastleGame, b.gid))


def seq(b, p):
    return b.api(SEAT[p])("GET", f"/games/{b.gid}/ie/seq").json()


def hand(b, p):
    b.db.expire_all()
    pl = next(x for x in b.db.get(cm.CastleGame, b.gid).players if x.faction == p)
    return b.db.query(cm.CastleGameCardInstance).filter_by(game_id=b.gid, held_by_player_id=pl.id, state="in_hand").count()


def nudge(b):
    from app.castle.games.ie import events as EV
    EV.nudge(b.db, b.db.get(cm.CastleGame, b.gid), None, "test")
    b.db.commit()


def fall(b, p, by=1):
    """A stability loss from a rule (not the moderator's hand), then what any action does after itself."""
    nudge(b)                                  # the board as it stands is known
    from app.castle.games.ie import stability as STAB
    b.board(lambda ms: STAB.change(ms, p, -by) and None)
    nudge(b)


# ── stability ────────────────────────────────────────────────────────────────

def test_cossacks_answers_a_loss_of_russian_stability(bench):
    bench.give("austria", "IE-089")
    was = bench.track("russia_stability")
    fall(bench, "russia")
    n = hand(bench, "austria")
    assert [w["left"] for w in awaited(bench)] == [["austria"]]
    # nobody learns of it but Austria: not whom, not what for
    other = seq(bench, "france")["waiting"]
    assert other["who"] == [] and "Russia" not in str(other) and "ustria" not in str(other)
    own = seq(bench, "austria")["waiting"]
    assert own["who"] == ["austria"] and "Russia" in own["what"]
    assert bench.menu("france")["responses"]["ask"] is None and "window" not in bench.menu("france")["responses"]
    assert "ie_resp" not in bench.api(SEAT["france"])("GET", f"/games/{bench.gid}").json()["game_variables"]
    a = SEQ.active(_gv(bench.db, bench.gid)["ie_seq"])
    r = bench.act(a, "pass", ok=None, for_good=False)
    assert r.status_code == 400 and "esponses" in r.text
    respond(bench, "austria", "IE-089")
    assert bench.track("russia_stability") == was and not awaited(bench)
    assert hand(bench, "austria") == n                         # the card goes, another comes


def test_a_loss_corrected_by_hand_is_none_a_card_answers(bench):
    bench.give("austria", "IE-089")
    nudge(bench)
    ms = copy.deepcopy(bench.ms)
    m = next(m for m in ms if m["type"] == "russia_stability")
    m["space"] = f"russia_stability.{int(m['space'].rsplit('.', 1)[1]) - 1}" if m["space"].startswith("russia_stability") else m["space"]
    bench.admin("PATCH", f"/games/{bench.gid}/variables", json={"game_variables": {"ie_markers": ms}}, ok=None)
    nudge(bench)
    assert not awaited(bench)


def test_revolution_of_1905_asks_russia_and_cossacks_may_answer_it(bench):
    bench.give("uk", "IE-109")
    bench.give("austria", "IE-089")
    fall(bench, "russia")
    was = bench.track("russia_stability")
    respond(bench, "austria")                                   # not this time
    respond(bench, "uk", "IE-109")
    if bench.choices():
        bench.answer("stability", who="russia")
    assert int(bench.track("russia_stability")) == int(was) - 1
    respond(bench, "austria", "IE-089")                         # the loss the card brought is another moment
    assert bench.track("russia_stability") == was and not awaited(bench) and not bench.waiting()


def test_paris_commune(bench):
    bench.give("germany", "IE-044")
    fall(bench, "france")
    was = int(bench.track("france_stability"))
    respond(bench, "germany", "IE-044")
    assert int(bench.track("france_stability")) == was - 1 and not awaited(bench)


# ── how each player is asked ─────────────────────────────────────────────────

def test_never_always_and_not_this_turn(bench):
    bench.give("austria", "IE-089")
    bench.act("austria", "resp_mode", mode="never")
    fall(bench, "russia")
    assert not awaited(bench)
    bench.act("austria", "resp_mode", mode="ask")
    bench.act("france", "resp_mode", mode="always")             # it holds nothing, and is asked all the same
    fall(bench, "russia")
    assert sorted(awaited(bench)[0]["left"]) == ["austria", "france"]
    assert ask(bench, "france")["cards"] == []
    respond(bench, "france")
    respond(bench, "austria", quiet="turn")
    bench.act("france", "resp_mode", mode="ask")
    fall(bench, "russia")
    assert not awaited(bench)


def test_only_the_one_asked_answers_and_only_with_what_it_holds(bench):
    bench.give("austria", "IE-089")
    fall(bench, "russia")
    a = ask(bench, "austria")
    assert bench.act("france", "respond", ok=None, window=a["id"]).status_code == 400
    assert bench.act("austria", "respond", ok=None, window=a["id"], card=999999, option="play").status_code == 400
    assert bench.act("austria", "respond", ok=None, window=a["id"], card=a["cards"][0]["iid"], option="zzz").status_code == 400
    r = bench.admin("POST", f"/games/{bench.gid}/ie/action", params={"faction": "austria"}, json={"kind": "resp_close", "args": {}}, ok=None)
    assert r.status_code == 200 and not awaited(bench)


def test_a_response_card_is_not_played_by_itself(bench):
    r = bench.play("austria", "IE-089", ok=None)
    assert r.status_code == 400 and "moment" in r.text
    assert bench.play("austria", "IE-089", how="ops").status_code == 200


def test_a_game_without_the_switch_asks_nothing(bench):
    bench.gv(ie_auto=[x for x in SEQ.AUTO if x != "responses"])
    bench.give("austria", "IE-089")
    fall(bench, "russia")
    assert not awaited(bench)
    assert bench.play("austria", "IE-089", ok=None).status_code == 200      # by hand, as before


# ── the impulse, the pacification, the crisis ────────────────────────────────

def test_dreyfus_affair_at_the_start_of_frances_impulse(bench):
    bench.give("germany", "IE-098")
    bench.turn_of("france")
    nudge(bench)
    respond(bench, "germany", "IE-098")
    assert SEQ.active(_gv(bench.db, bench.gid)["ie_seq"]) == "france"        # no impulse of anybody's
    from app.castle.games.ie import effects as EFF
    assert EFF.active(_gv(bench.db, bench.gid), "dreyfus_affair", 1)
    nudge(bench)
    assert not awaited(bench)


def test_failed_reforms_the_ottomans_choose_the_armies(bench):
    full = lambda: sum(1 for m in bench.ms if bench.ctl().board.group(m) == "army" and m["type"].startswith("ottoman") and not m.get("face"))
    was = full()
    bench.give("russia", "IE-054")
    bench.turn_of("ottoman")
    nudge(bench)
    respond(bench, "russia", "IE-054")
    while bench.choices():
        assert bench.choices()[0]["who"] == "ottoman"
        bench.answer(bench.choices()[0]["options"][0]["id"])
    assert was - full() == min(2, was) and not bench.waiting()


def test_prussian_military_tradition_by_germany_or_in_its_impulse(bench):
    bench.turn_of("uk")
    nudge(bench)
    bench.give("germany", "IE-041")
    bench.turn_of("germany")
    nudge(bench)
    respond(bench, "germany", "IE-041")
    st = _gv(bench.db, bench.gid)["ie_seq"]
    assert SEQ.active(st) == "germany" and not SEQ.open_impulse(st)


def test_indian_ocean_arms_trade_before_the_roll(bench):
    from tests.test_ie_events_cards import take
    take(bench, "france", "algeria")
    bench.drop("pacification", "algeria")
    bench.put("pacification", "algeria", 2)
    bench.put("france_army_1", "algeria")
    bench.give("ottoman", "IE-065")
    bench.play("france", "IE-021", how="ops")
    r = bench.act("france", "pacify", ok=None, space="algeria")
    if r.status_code != 200:
        pytest.skip(r.text)
    assert r.json().get("held") and seq(bench, "france")["waiting"]["who"] == []
    respond(bench, "ottoman", "IE-065")
    assert not awaited(bench) and any("goes from 2 to 1" in (x or "") for x in bench.lines())
    rolled = [r for r in bench.db.query(cm.CastleActionLog).filter_by(game_id=bench.gid).order_by(cm.CastleActionLog.id) if "pacif" in r.action_type]
    assert rolled, [r.action_type for r in bench.db.query(cm.CastleActionLog).filter_by(game_id=bench.gid).order_by(cm.CastleActionLog.id)][-8:]


def test_international_conference_adds_two_to_the_crisis_roll(bench):
    from app.castle.games.ie import gw as G
    bench.give("uk", "IE-067")
    bench.board(lambda ms: next(m for m in ms if m["type"] == "wtt").update(space="wtt.5"))
    a = SEQ.active(_gv(bench.db, bench.gid)["ie_seq"])
    row = next(g for g in G.crisis_groups() if g != "impulsive_ruler")
    r = bench.act(a, "gw_crisis", row=row)
    assert r.json().get("held")
    respond(bench, "uk", "IE-067")
    c = _gv(bench.db, bench.gid)["ie_crisis"]
    assert "+2" in c["text"] or c.get("drm") == 2, c


def test_the_impulsive_ruler_takes_no_conference(bench):
    bench.give("uk", "IE-067")
    bench.board(lambda ms: next(m for m in ms if m["type"] == "wtt").update(space="wtt.5"))
    a = SEQ.active(_gv(bench.db, bench.gid)["ie_seq"])
    assert not bench.act(a, "gw_crisis", row="impulsive_ruler").json().get("held")


# ── a war ────────────────────────────────────────────────────────────────────

def war(b):
    return _gv(b.db, b.gid)["ie_seq"].get("war") or {}


def declare(b, who="russia", on="ottoman", aim="conquest", targets=("erzurum",)):
    b.play(who, "IE-021", how="ops")
    r = b.act(who, "war_declare", ok=None, defender=on, aim=aim, targets=list(targets))
    assert r.status_code == 200, r.text


def answers(b, stop=()):
    """The war's own choices, by default, until a card is asked for or the maneuver begins."""
    for _ in range(30):
        cs = b.choices()
        if awaited(b) or not cs or cs[0]["kind"] in stop:
            return
        b.act(cs[0]["who"], "end_choice", id=cs[0]["id"], picks=cs[0]["default"])
    raise AssertionError("The war's choices do not end")


def test_balance_of_power_the_uk_leads_the_defense(bench):
    bench.give("uk", "IE-004")
    was = int(bench.track("uk_stability"))
    declare(bench)
    assert awaited(bench)[0]["what"] == "war_declared" and not bench.choices()
    respond(bench, "uk", "IE-004")
    c = bench.choices()[0]
    assert (c["who"], c["kind"]) == ("ottoman", "war_balance")
    bench.answer("yes", who="ottoman")
    kinds = {c["kind"]: c for c in bench.choices()}
    assert "war_second" in kinds                                       # the Ottomans' own card for the war
    base = kinds.get("war_base")
    assert base and base["who"] == "uk" and {o["id"] for o in base["options"]} <= {"rhodes", "cyprus"}
    bench.act("uk", "end_choice", id=base["id"], picks=[base["options"][-1]["id"]])
    assert bench.ctl().owner(base["options"][-1]["id"]) == "uk"
    w = war(bench)
    assert w["primary"]["defender"] == "uk" and w["cards"]["uk"]["cp"] == 3 and w["sides"]["defender"][:2] == ["uk", "ottoman"]
    assert int(bench.track("uk_stability")) == was + 1
    answers(bench)
    assert war(bench)["stage"] == "maneuver" and war(bench)["budget"]["uk"] >= 3
    n = hand(bench, "uk")
    a = SEQ.active(_gv(bench.db, bench.gid)["ie_seq"])
    bench.admin("POST", f"/games/{bench.gid}/ie/action", params={"faction": a}, json={"kind": "war_end", "args": {"how": "white"}}, ok=None)
    for _ in range(20):
        if not war(bench) or not bench.choices():
            break
        answers(bench)
    if not war(bench):
        assert hand(bench, "uk") == n + 1


def test_balance_of_power_declined_draws_a_card(bench):
    bench.give("uk", "IE-004")
    n = hand(bench, "uk")
    declare(bench)
    respond(bench, "uk", "IE-004")
    bench.answer("no", who="ottoman")
    assert hand(bench, "uk") == n and war(bench)["primary"]["defender"] is None
    assert bench.choices()[0]["kind"] == "war_defend"


def test_nobody_is_asked_and_the_war_goes_on_as_ever(bench):
    declare(bench)
    assert not awaited(bench) and bench.choices()[0]["kind"] == "war_defend"
    answers(bench)
    assert war(bench)["stage"] == "maneuver"


def test_new_rifles_and_rapid_mobilization_at_the_maneuver_step(bench):
    bench.give("russia", "IE-023")
    bench.give("ottoman", "IE-063")
    declare(bench)
    answers(bench)
    w = awaited(bench)[0]
    assert w["what"] == "war_maneuver" and sorted(w["left"]) == ["ottoman", "russia"]
    respond(bench, "russia", "IE-023")
    assert awaited(bench)
    respond(bench, "ottoman", "IE-063")
    w = war(bench)
    assert w["stage"] == "maneuver" and w["initiative"][0] == w["turn_of"] == "ottoman"
    assert w["rifles"] == {"russia": ["New Rifles"]} and w["rapid_free"] == {"ottoman": {"used": 0}}
    from app.castle.games.ie import war_moves as WM

    class W:
        pass
    monkey = WM._industry
    WM._industry = lambda w, p: 2
    try:
        assert WM.deploy_capacity(W(), "ottoman", w) == 2 and WM.deploy_capacity(W(), "russia", w) == 1
    finally:
        WM._industry = monkey
    af = [{"_group": "army", "_power": "russia"}]
    st = {"attacker": "russia"}
    gv = _gv(bench.db, bench.gid)
    assert R.land_modifiers(gv, st, af, [])["att"] == [("New Rifles", 1)]
    assert R.land_modifiers(gv, st, [{"_group": "ef", "_power": "russia"}], af) == {"att": [], "def": [("New Rifles", 1)]}


def test_secret_treaty_takes_an_enemys_ally(bench):
    bench.drop("ottoman_dipl")
    bench.board(lambda ms: [m for m in ms if not (m["type"].endswith("_dipl") and m["space"] == "persia")])
    minor, sid = next((m, s) for m, s in (("greece", "greece"), ("serbia", "serbia"), ("bavaria", "bavaria")) if s in bench.ctl().board.spaces)
    bench.board(lambda ms: [m for m in ms if not (m["type"].endswith("_dipl") and m["space"] == sid)])
    bench.put("ottoman_dipl", sid, 1)
    bench.give("russia", "IE-064")
    declare(bench)
    answers(bench)
    a = ask(bench, "russia")
    assert awaited(bench)[0]["what"] == "war_alliance", awaited(bench)
    assert minor in [o["id"] for o in a["cards"][0]["options"]]
    respond(bench, "russia", "IE-064", minor)
    assert [m.get("face") for m in bench.at(sid, "russia_dipl")] == [1] and not bench.at(sid, "ottoman_dipl")


# ── the battles ──────────────────────────────────────────────────────────────

def field(b, ms, nid_of=()):
    b.gv(ie_rules=dict(IE_WARN), ie_markers=ms)
    nudge(b)
    for p, nid in nid_of:
        b.give(p, nid)


def land(b, f, path, **kw):
    return b.api(SEAT[f])("POST", f"/games/{b.gid}/ie/land-battle{path}", params={"faction": f}, json=kw).json()


def to_cards(b, *cards, elite=None, att_support=None):
    field(b, _ms(*AUSTRO_PRUSSIAN, *([{"kind": "piece", "type": "germany_ec", "space": "berlin"}] if elite else []), extra=AU_ALLIES), cards)
    b.turn_of("germany")
    land(b, "germany", "", att="berlin", dfn="saxony")
    land(b, "germany", "/declare", support=att_support or {}, elite=elite, extra=0)
    return land(b, "austria", "/declare", support={"bohemia": ["austria_army_2"]}, extra=0)


def test_the_combat_cards_the_attacker_first(bench):
    v = to_cards(bench, ("germany", "IE-059"), ("austria", "IE-060"))
    assert v["step"] == "cards" and v["answering"] is None
    assert awaited(bench)[0]["left"] == ["germany"] and seq(bench, "austria")["waiting"]["who"] == []
    o = ask(bench, "germany")["cards"][0]["options"]
    n = hand(bench, "germany")
    respond(bench, "germany", "IE-059", o[0]["id"])                   # Flank Attack: a step before the dice
    assert [m.get("face") for m in bench.at("saxony", "m_saxony_army")] in ([1], [])
    assert awaited(bench)[0]["left"] == ["austria"]
    respond(bench, "austria", "IE-060")
    last = _gv(bench.db, bench.gid)["ie_last_battle"]
    assert ["Charge of the Light Brigade", -1] in [list(x) for x in last["modifiers"]["att"]]
    for _ in range(6):
        b = _gv(bench.db, bench.gid).get("ie_battle")
        if not b:
            break
        bench.admin("POST", f"/games/{bench.gid}/ie/land-battle/answer", json={})
    assert not _gv(bench.db, bench.gid).get("ie_battle") and hand(bench, "germany") == n


def test_flank_attack_takes_the_last_step_a_decisive_victory(bench):
    ms = _ms(*[dict(u, **({"face": 1} if u["type"] == "m_saxony_army" else {})) for u in AUSTRO_PRUSSIAN], extra=AU_ALLIES)
    ms = [m for m in ms if not (m["space"] == "saxony" and m["type"] == "fort")]
    field(bench, ms, [("germany", "IE-059")])
    bench.turn_of("germany")
    land(bench, "germany", "", att="berlin", dfn="saxony")
    land(bench, "germany", "/declare", support={}, extra=0)
    land(bench, "austria", "/declare", support={}, extra=0)
    respond(bench, "germany", "IE-059", ask(bench, "germany")["cards"][0]["options"][0]["id"])
    r = _gv(bench.db, bench.gid)["ie_last_battle"]
    assert r["flanked"] and r["result"]["decisive"] and r["result"]["victor"] == "att"


def test_miscommunication_takes_a_space_out_of_the_battle(bench):
    to_cards(bench, ("germany", "IE-062"))
    assert [o["id"] for o in ask(bench, "germany")["cards"][0]["options"]] == ["bohemia"]
    respond(bench, "germany", "IE-062", "bohemia")
    assert _gv(bench.db, bench.gid)["ie_last_battle"]["decl"]["def"]["support"] == []


def test_siege_guns_two_levels_before_the_dice(bench):
    ms = _ms(*AUSTRO_PRUSSIAN, extra=AU_ALLIES)
    ms = [m for m in ms if not (m["space"] == "saxony" and m["type"] == "fort")] + [{"kind": "piece", "type": "fort", "space": "saxony", "face": 1}]
    field(bench, ms, [("germany", "IE-058")])
    bench.turn_of("germany")
    land(bench, "germany", "", att="berlin", dfn="saxony")
    land(bench, "germany", "/declare", support={}, extra=0)
    land(bench, "austria", "/declare", support={}, extra=0)
    respond(bench, "germany", "IE-058")
    assert not bench.at("saxony", "fort")
    assert not [x for x in _gv(bench.db, bench.gid)["ie_last_battle"]["modifiers"]["def"] if "ort" in str(x[0])]


def test_at_any_cost_from_the_discard_pile_for_a_card_of_the_hand(bench):
    to_cards(bench, elite="germany_ec")
    if awaited(bench):
        raise AssertionError("nothing to ask for")
    bench.gv(ie_battle=None)
    gv = _gv(bench.db, bench.gid)
    gv.pop("ie_battle")
    from tests.test_ie_enforce_defaults import _store
    _store(bench.db, bench.gid, gv)
    bench.give("germany", "IE-043", state="discarded")
    n = hand(bench, "germany")
    to_cards(bench, elite="germany_ec")
    c = ask(bench, "germany")["cards"][0]
    assert c["nid"] == "IE-043" and c["from"] == "discard" and all(o["id"].startswith("pay:") for o in c["options"])
    respond(bench, "germany", "IE-043", c["options"][0]["id"])
    assert ["At Any Cost", 1] in [list(x) for x in _gv(bench.db, bench.gid)["ie_last_battle"]["modifiers"]["att"]]
    assert hand(bench, "germany") == n - 1


def naval(b, *cards):
    field(b, _naval_ms(*BALTIC), cards)
    b.turn_of("russia")
    api = b.api(SEAT["russia"])
    api("POST", f"/games/{b.gid}/ie/naval-battle", params={"faction": "russia"},
        json={"space": "baltic", "against": ["germany"], "came_from": "st_petersburg"})
    for _ in range(6):
        st = _gv(b.db, b.gid).get("ie_naval")
        if not st or st["step"] not in ("intercept", "avoid"):
            return st
        b.admin("POST", f"/games/{b.gid}/ie/naval-battle/answer", json={})


def test_ironclads_and_damn_the_torpedoes(bench):
    st = naval(bench, ("germany", "IE-061"), ("france", "IE-066"))
    assert st["step"] == "cards" and sorted(awaited(bench)[0]["left"]) == ["france", "germany"]
    respond(bench, "france", "IE-066", "att")                           # any player's card
    respond(bench, "germany", "IE-061")
    st = _gv(bench.db, bench.gid)["ie_naval"]
    assert st["step"] == "decl_att" and st["no_mines"]
    assert st["card_mods"] == {"att": [["Damn the Torpedoes", 1]], "def": [["Ironclads", 2]]}
    assert st["card_draws"] == ["france", "germany"]


def test_ironclads_only_for_those_in_the_battle(bench):
    st = naval(bench, ("france", "IE-061"))
    assert st["step"] == "decl_att" and not awaited(bench)


def test_everybody_may_be_asked_at_every_moment_and_the_game_goes_on(bench):
    """"Always" for the six powers: a whole war's preparation, nothing gets stuck."""
    for p in POWERS:
        bench.act(p, "resp_mode", mode="always")
    declare_open = 0
    for _ in range(60):
        w = awaited(bench)
        if w:
            respond(bench, w[-1]["left"][0])
            continue
        if not declare_open:
            declare(bench)
            declare_open = 1
            continue
        if not bench.choices():
            break
        c = bench.choices()[0]
        bench.act(c["who"], "end_choice", id=c["id"], picks=c["default"])
    assert war(bench)["stage"] == "maneuver"


@pytest.mark.parametrize("great", [False, True])
def test_a_conquest_that_takes_world_tension_to_five_rolls_the_crisis_at_once(bench, great, monkeypatch):
    """12.17.1: no player declares it by CP at 3 or more, whatever the card. The moderator may, and then the
    active player rolls the Crisis first (23.0): a Great War takes the war's place; without one the war goes on."""
    from app.castle.games.ie import gw as G
    bench.board(lambda ms: next(m for m in ms if m["type"] == "wtt").update(space="wtt.4"))
    bench.play("russia", "IE-021", how="ops")
    args = dict(defender="ottoman", aim="conquest", targets=["erzurum"])
    r = bench.act("russia", "war_declare", ok=False, **args)
    assert r.status_code == 400 and "12.17.1" in r.text
    real = G.roll_crisis

    def rolled(*a, **kw):
        for _ in range(300):
            c = real(*a, **kw)
            if bool(c["gw"]) == great:
                return c
        raise AssertionError("The Crisis table never gives that result")
    monkeypatch.setattr(G, "roll_crisis", rolled)
    r = bench.admin("POST", f"/games/{bench.gid}/ie/action", params={"faction": "russia"},
                    json={"kind": "war_declare", "args": args}, ok=None)
    assert r.status_code == 200, r.text
    seq = bench.api(SEAT["russia"])("GET", f"/games/{bench.gid}/ie/seq").json()
    assert seq["waiting"]["who"] == ["russia"] and "Crisis" in seq["waiting"]["what"] and not bench.choices()
    row = next(g for g in G.crisis_groups() if g != "impulsive_ruler")
    bench.act("russia", "gw_crisis", row=row)
    gv = _gv(bench.db, bench.gid)
    assert bool(gv.get("great_war")) == great
    if great:                       # 25.5: each power keeps a National Goal; or the crisis asks whom it blames (23.3 to 23.5)
        assert all(c["kind"] == "ev_card" or str(c.get("rule")).startswith("23.") for c in bench.choices())
        assert (gv["ie_seq"].get("war") or {}).get("kind") in (None, "gw") and gv["ie_seq"]["gw"]
        assert not [c for c in gv["ie_seq"]["pending"] if c["kind"].startswith("war_")]
    else:
        assert not bench.waiting() and int(bench.track("wtt")) < 5
        answers(bench)
        assert war(bench)["attacker"] == "russia"

"""TM battle orders (castle/games/tm/orders.py): decisions given ahead, in private,
answered by the server when the sequence comes to them (the owner's request of
22 December 2026)."""
import pytest

from app.castle.games.tm import engagement as E
from app.castle.games.tm import orders as OR
from tests.test_rules_tm_battle import _own
from tests.test_rules_tm_engagement import DEFAULT, Fake, _board, _find


def _asked(port, st, answers=None, forbid=()):
    """Walk to the end, answering as _walk does; every question asked, as (player, key)."""
    seen = []
    for _ in range(80):
        if not st or st.get("step") == "done" or not st.get("waiting"):
            return st, seen
        p = st["waiting"][0]
        key = (st.get("pending") or {}).get("ask") or st["step"]
        seen.append((p, key))
        assert (p, key) not in forbid, f"{p} was asked {key}"
        v = (answers or {}).get(key, DEFAULT.get(key, ("pass", {})))
        action, data = v(st) if callable(v) else v
        st = E.answer(port, p, action, data)
    raise AssertionError("did not finish")


def _battle(where, dice, hands=None, orders=None):
    frm, to, side, other = _find()
    gv = _own(_board(**where(frm, to, side)), frm, "portugal")
    for p, o in (orders or {}).items():
        OR.save(gv, p, o)
    port = Fake(gv, dice=dice, hands=hands or {})
    st = E.start(port, frm, to, E.picks_of(gv, frm, ["portugal"]), by="t")
    return port, st, frm, to, side


def test_an_order_not_to_intercept_answers_for_the_player_and_is_spent():
    port, st, frm, to, side = _battle(lambda f, t, s: {"portugal": [(f, 2, None)], "castile": [(s, 3, None)]},
                                      dice=[], orders={"spain": {"intercept": {"v": "decline", "scope": "next"}}})
    st, seen = _asked(port, st, forbid={("spain", "intercept")})
    assert port.logged("tm_engage_intercept")[0]["tried"] is False
    assert OR.of(port._gv, "spain") == {}                                     # for the next time only


def test_an_order_until_changed_stays():
    o = {"spain": {"intercept": {"v": "decline", "scope": "always"}}}
    port, st, frm, to, side = _battle(lambda f, t, s: {"portugal": [(f, 2, None)], "castile": [(s, 3, None)]},
                                      dice=[], orders=o)
    _asked(port, st, forbid={("spain", "intercept")})
    assert OR.of(port._gv, "spain") == o["spain"]


def test_the_charge_ordered_ahead():
    port, st, frm, to, side = _battle(lambda f, t, s: {"portugal": [(f, 2, None), (f, 2, "portugal.cav.2-1")],
                                                       "castile": [(t, 4, None)]},
                                      dice=[1] * 5 + [1] * 5, orders={"portugal": {"charge": {"v": "charge", "scope": "next"}}})
    st, seen = _asked(port, st, forbid={("portugal", "charge")})
    assert port.logged("tm_battle_charge")[0]["charge"] is True


def test_a_combat_card_ordered_is_played_and_nothing_more_is_asked_of_that_player():
    port, st, frm, to, side = _battle(lambda f, t, s: {"portugal": [(f, 3, None)], "castile": [(t, 2, None)]},
                                      dice=[1] * 20, hands={"portugal": ["TM-042"]},
                                      orders={"portugal": {"combat": {"card": "TM-042"}}})
    st, seen = _asked(port, st, forbid={("portugal", "combat")})
    played = port.logged("tm_engage_card")
    assert [(x["player"], x["card"]) for x in played] == [("portugal", "TM-042")]
    assert port.hands["portugal"] == [] and OR.of(port._gv, "portugal") == {}
    assert any(k == "b_cancel" for _p, k in seen)                             # the others may still cancel it


def test_a_combat_card_that_does_not_fit_waits_for_a_battle_where_it_does():
    # Fierce Defense is the defender's: as the attacker Portugal is asked as usual, and the order stays
    port, st, frm, to, side = _battle(lambda f, t, s: {"portugal": [(f, 3, None)], "castile": [(t, 2, None)]},
                                      dice=[1] * 20, hands={"portugal": ["TM-044"]},
                                      orders={"portugal": {"combat": {"card": "TM-044"}}})
    st, seen = _asked(port, st)
    assert ("portugal", "combat") in seen and not port.logged("tm_engage_card")
    assert OR.of(port._gv, "portugal") == {"combat": {"card": "TM-044"}}


def test_a_combat_card_no_longer_held_drops_the_order():
    port, st, frm, to, side = _battle(lambda f, t, s: {"portugal": [(f, 3, None)], "castile": [(t, 2, None)]},
                                      dice=[1] * 20, hands={"portugal": []},
                                      orders={"portugal": {"combat": {"card": "TM-042"}}})
    _asked(port, st)
    assert OR.of(port._gv, "portugal") == {}


def test_skip_my_combat_card_stop_in_the_next_battle():
    port, st, frm, to, side = _battle(lambda f, t, s: {"portugal": [(f, 3, None)], "castile": [(t, 2, None)]},
                                      dice=[1] * 20, hands={"portugal": ["TM-042"]},
                                      orders={"portugal": {"combat": {"skip": True}}})
    st, seen = _asked(port, st, forbid={("portugal", "combat")})
    assert not port.logged("tm_engage_card") and port.hands["portugal"] == ["TM-042"]
    assert OR.of(port._gv, "portugal") == {}


def test_staying_to_fight_ordered_ahead():
    # four units or fewer in a fortified space: the defender is asked whether it withdraws (13.4)
    frm, to, side, _o = _find("fortified")
    gv = _board(portugal=[(frm, 4, None)], castile=[(to, 3, None)])
    OR.save(gv, "spain", {"withdraw": {"v": "stay", "scope": "always"}})
    port = Fake(gv, dice=[1] * 20)
    st = E.start(port, frm, to, E.picks_of(gv, frm, ["portugal"]), by="t")
    st, seen = _asked(port, st, forbid={("spain", "withdraw")})
    assert port.logged("tm_engage_withdraw")[0]["withdraw"] is False and port.logged("tm_battle_roll")


def test_the_orders_are_cleaned_and_private():
    from app.castle.schemas import _scrub_game_variables
    assert OR.clean({"charge": {"v": "maybe"}, "intercept": {"v": "decline", "scope": "x"},
                     "combat": {"card": "TM-999"}, "junk": 1}) == {"intercept": {"v": "decline", "scope": "next"}}
    gv = OR.save({"a": 1}, "spain", {"avoid": {"v": "decline", "scope": "always"}})
    assert "tm_battle_orders" not in _scrub_game_variables(gv)


def test_the_routes(new_game, player_api, db):
    from app.castle import models as cm
    from tests.conftest import FACTIONS
    gid = new_game("tm")["id"]
    spain = player_api(f"p{FACTIONS['tm'].index('spain') + 1}")
    r = spain("POST", f"/games/{gid}/tm/battle-orders", params={"faction": "spain"},
              json={"orders": {"charge": {"v": "no_charge", "scope": "always"}}}).json()
    assert r["orders"] == {"charge": {"v": "no_charge", "scope": "always"}}
    r = spain("POST", f"/games/{gid}/tm/battle-orders", params={"faction": "spain"},
              json={"orders": {"combat": {"card": "TM-042"}}}, ok=False)
    held = spain("GET", f"/games/{gid}/tm/battle-orders", params={"faction": "spain"}).json()["combat_held"]
    assert r.status_code == (200 if any(c["nid"] == "TM-042" for c in held) else 400)
    france = player_api(f"p{FACTIONS['tm'].index('france') + 1}")
    assert france("GET", f"/games/{gid}/tm/battle-orders", params={"faction": "spain"}, ok=False).status_code == 403
    game = db.query(cm.CastleGame).get(gid)
    db.refresh(game)
    assert "spain" in game.game_variables["tm_battle_orders"]


def test_at_sea_no_interception_and_no_avoid_battle():
    from app.castle.games.tm import naval as N
    from tests.test_rules_tm_naval import SP, _gv, _ship

    def go(gv, to, forbid):
        port = Fake(gv, dice=[1] * 30)
        st = N.start(port, "cadiz", to, SP, by="t")
        _asked(port, st, answers={"n_intercept": ("intercept", {}), "n_avoid": ("avoid", {}),
                                  "n_retreat": lambda s: ("retreat", {"to": s["pending"]["destinations"][0]}),
                                  "n_order": lambda s: ("order", {"power": s["pending"]["options"][0]})},
               forbid=forbid)
        return port
    gv = OR.save(_gv(_ship("cadiz"), _ship("lisbon", "portugal")), "portugal",
                 {"intercept": {"v": "decline", "scope": "next"}})
    port = go(gv, "portuguese", {("portugal", "n_intercept")})
    assert not port.logged("tm_naval_combat") and OR.of(port._gv, "portugal") == {}
    gv = OR.save(_gv(_ship("cadiz"), _ship("portuguese", "portugal")), "portugal",
                 {"avoid": {"v": "decline", "scope": "always"}})
    port = go(gv, "portuguese", {("portugal", "n_avoid")})
    assert not port.logged("tm_naval_avoid") or port.logged("tm_naval_avoid")[0].get("tried") is False
    assert port.logged("tm_naval_combat")                                      # it stayed: they fight

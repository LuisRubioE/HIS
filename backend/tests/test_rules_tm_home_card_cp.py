"""11.0, the box "Important" after the Player Card actions: a Home card played for CP
(or whose event grants CP) recruits only units of its own major power, and its moves,
assaults, foreign wars and naval transports need a land unit of that power; a
resource that extends the impulse is limited the same way. Tanto Monta, Monta Tanto
is both Castile's and Aragon's, so it has no limit. The table's report of 20 Dec 2026:
France played the Catalan Home card for CP and built French troops."""
import pytest

from app.castle.games.tm import actions as A
from app.castle.games.tm import engagement as E
from app.castle.games.tm import impulses as IMP
from tests.test_rules_tm_grants import _gv, _row


def _home(gv, card, home=None):
    e = gv["tm_impulse"]["log"][0]
    e["card"] = card
    if home is not None:
        e["home"] = home
    return gv


def _powers(gv, player, action):
    return {p for s, p in A._targets(gv, 1, player, action) if s in {o["value"] for o in A.choices(gv, 1, player, action)}}


def test_the_catalan_home_card_recruits_only_catalans():
    gv = _home(_gv("france", kind="ops", cp=5), "Consell del Principat", ["catalonia"])
    assert _powers(gv, "france", "regular") == {"catalonia"}
    assert _powers(gv, "france", "militia") == {"catalonia"}
    paris_like = next(s for s, p in A._targets(_gv("france", kind="ops", cp=5), 1, "france", "regular") if p == "france")
    with pytest.raises(A.Refused):
        A.execute(gv, 1, "france", "regular", paris_like)
    m = A.menu(gv, 1, "france")
    assert "Catalonia" in _row(m, "artillery")["why_not"]          # Catalonia has no artillery: nothing left
    assert any("Home card Consell del Principat" in n for n in m["grants"])


def test_a_french_home_card_recruits_no_catalans_and_an_ordinary_card_both():
    gv = _home(_gv("france", kind="ops", cp=5), "The Rise of France", ["france"])
    assert _powers(gv, "france", "regular") == {"france"}
    assert _powers(_gv("france", kind="ops", cp=5), "france", "regular") == {"france", "catalonia"}


def test_tanto_monta_has_no_limit_and_the_crown_of_aragon_has():
    gv = _home(_gv("spain", kind="ops", cp=6), "Tanto Monta, Monta Tanto")
    assert IMP.home_limit(gv["tm_impulse"], 1, "spain") is None
    assert _powers(gv, "spain", "regular") == {"castile", "aragon"}
    gv = _home(_gv("spain", kind="ops", cp=5), "The Crown of Aragon", IMP.home_powers("TM-007"))
    assert _powers(gv, "spain", "regular") == {"aragon"}


def test_an_impulse_noted_before_the_fix_is_known_by_the_card_s_name():
    gv = _home(_gv("france", kind="ops", cp=5), "Consell del Principat")       # no "home" in the entry
    assert IMP.home_limit(gv["tm_impulse"], 1, "france") == {"card": "Consell del Principat", "powers": ["catalonia"]}


def test_the_limit_holds_after_a_resource_extends_the_impulse():
    gv = _home(_gv("france", kind="ops", cp=5), "Consell del Principat", ["catalonia"])
    st, _w = IMP.extend(gv["tm_impulse"], 1, "france", "Naval resource", 2)
    assert IMP.home_refusal(st, 1, "france", "regular", ["france"])
    assert IMP.home_refusal(st, 1, "france", "regular", ["catalonia"]) is None


def test_a_move_or_assault_needs_a_land_unit_of_the_home_card_s_power():
    st = _home(_gv("france", kind="ops", cp=5), "Consell del Principat", ["catalonia"])["tm_impulse"]
    french = [{"cls": "france|reg|", "n": 2}, {"item": {"kind": "leader", "id": "anjou"}}]
    mixed = french + [{"cls": "catalonia|mil|", "n": 1}]
    assert E.land_unit_powers(french) == ["france"]
    why = IMP.home_refusal(st, 1, "france", "move_clear", E.land_unit_powers(french))
    assert why and "land unit of Catalonia" in why
    assert IMP.home_refusal(st, 1, "france", "move_clear", E.land_unit_powers(mixed)) is None
    assert IMP.home_refusal(st, 1, "france", "assault", ["france"])
    assert IMP.home_refusal(st, 1, "france", "foreign_war", ["france"])
    assert IMP.home_refusal(st, 1, "france", "naval_transport", ["catalonia"]) is None
    # the other actions of the Player Card are not limited
    assert IMP.home_refusal(st, 1, "france", "squadron", ["france"]) is None
    assert IMP.home_refusal(st, 1, "france", "naval_move", []) is None
    assert IMP.home_refusal(st, 1, "france", "control", []) is None


def test_an_ordinary_card_s_cp_have_no_home_limit():
    st = _gv("france", kind="ops", cp=5)["tm_impulse"]
    assert IMP.home_limit(st, 1, "france") is None
    assert IMP.home_refusal(st, 1, "france", "move_clear", ["france"]) is None


def test_the_impulse_records_the_home_card_when_it_is_played():
    st, _w = IMP.note(None, 1, "france", "ops", set(), card="Consell del Principat", cp=5,
                      home=IMP.home_powers("TM-009"))
    assert st["log"][-1]["home"] == ["catalonia"]
    st = IMP.open_headline(None, 1, "muslim", "The Alhambra in Granada", home=IMP.home_powers("TM-001"))
    assert IMP.home_limit(st, 1, "muslim")["powers"] == ["nasrid"]
    assert IMP.home_powers("TM-005") is None and IMP.home_powers("TM-130") is None


def test_the_action_menu_refuses_a_french_regular_with_the_catalan_card(new_game, admin_api, db):
    from tests.test_tm_action_undo import _setup
    import copy
    gid = _setup(new_game, admin_api, db, player="france")
    from app.castle import models as cm
    db.expire_all()
    gv = copy.deepcopy(db.query(cm.CastleGame).get(gid).game_variables)
    gv["tm_impulse"]["log"][0].update(card="Consell del Principat", home=["catalonia"])
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": {"tm_impulse": gv["tm_impulse"]}})
    m = admin_api("GET", f"/games/{gid}/tm/actions", params={"faction": "france"}).json()
    labels = [o["label"] for o in _row(m, "regular")["choices"]]
    assert labels and all("(Catalonia)" in x for x in labels)
    french = next(s for s, p in A._targets(gv, 1, "france", "regular") if p == "france")
    r = admin_api("POST", f"/games/{gid}/tm/actions", params={"faction": "france"},
                  json={"action": "regular", "choice": french}, ok=False)
    assert r.status_code == 400
    admin_api("POST", f"/games/{gid}/tm/actions", params={"faction": "france"},
              json={"action": "regular", "choice": _row(m, "regular")["choices"][0]["value"]})


def test_a_french_war_under_its_minimum_takes_the_player_s_first_recruits_catalans_too(monkeypatch):
    """20.9 "the first units that player recruits must go to a Foreign War": the player's,
    so not even the Catalan Home card recruits Catalans then (the owner's ruling of 20 Dec 2026)."""
    gv = _home(_gv("france", kind="ops", cp=5), "Consell del Principat", ["catalonia"])
    monkeypatch.setattr(A, "_fw_short", lambda gv, player: ["war_burgundy"] if player == "france" else [])
    monkeypatch.setattr(A, "_fw_boxes", lambda gv, player: [("war_burgundy", "france")] if player == "france" else [])
    plain = _gv("france", kind="ops", cp=5)
    assert {p for s, p in A._targets(plain, 1, "france", "regular")} == {"france"}      # no Catalans at all
    assert A.choices(gv, 1, "france", "regular") == []
    why = _row(A.menu(gv, 1, "france"), "regular")["why_not"]
    assert "under its minimum" in why and "20.9" in why and "Catalonia" in why


def test_the_catalan_card_never_fights_a_french_foreign_war(monkeypatch):
    """11.0 "Fight Foreign War": a land unit of the Home card's power must take part; on
    France's war cards only French units fight (the owner, 20 Dec 2026)."""
    monkeypatch.setattr(E, "land_unit_powers_at", lambda gv, box: ["france"] if box == "war_burgundy" else [])
    gv = _home(_gv("france", kind="ops", cp=5), "Consell del Principat", ["catalonia"])
    why = _row(A.menu(gv, 1, "france"), "foreign_war")["why_not"]
    assert why and "fight foreign war" in why and "land unit of Catalonia" in why
    gv = _home(_gv("france", kind="ops", cp=5), "The Power of the Crown", ["france"])
    assert not _row(A.menu(gv, 1, "france"), "foreign_war").get("why_not")
    assert not _row(A.menu(_gv("france", kind="ops", cp=5), 1, "france"), "foreign_war").get("why_not")

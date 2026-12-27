"""Whose move it is (castle/waits.py; 25 Dec 2026): the lists of games say what each table asks
of the reader and whom it waits for, and a player the table begins to wait for gets a push of
their own. A private card window is told to its own player and to nobody else."""
from datetime import datetime, timedelta, timezone

import pytest

from app import models as hm, push_utils
from app.castle import models as cm, push_dispatcher, waits

READY = "/games/{}/diplomacy/ready"


def _turn2(db, gid):
    db.get(cm.CastleGame, gid).current_turn = 2
    db.commit()


def _row(api, gid):
    return next(g for g in api("GET", "/games").json() if g["id"] == gid)


@pytest.fixture
def pushes(db, users, monkeypatch):
    """[(user name, payload)]: every player has a phone."""
    out, names = [], {}
    for n in ("p1", "p2", "p3", "p4"):
        db.add(hm.PushSubscription(user_id=users[n]["id"], endpoint=f"https://push.invalid/{n}", p256dh_key="k", auth_key="a"))
        names[f"https://push.invalid/{n}"] = n
    db.commit()
    for x in (push_utils, push_dispatcher):
        monkeypatch.setattr(x, "is_configured", lambda: True)
    monkeypatch.setattr(push_utils, "_send_one", lambda sub, p: (out.append((names[sub.endpoint], p)) or True, 201))
    yield out
    db.query(hm.PushSubscription).filter(hm.PushSubscription.endpoint.like("https://push.invalid/%")).delete(synchronize_session=False)
    db.commit()


def _moves(pushes):
    return [(n, p) for n, p in pushes if p["title"].startswith("⏳")]


def _announcements(db, player_api, gid):
    """The negotiation over: the table waits for the Muslim (p1) alone."""
    for n, f in (("p2", "portugal"), ("p3", "spain"), ("p4", "france")):
        player_api(n)("POST", READY.format(gid), json={"faction": f})


def test_the_list_says_what_the_table_asks_of_me_and_whom_it_waits_for(new_game, player_api, db):
    gid = new_game("tm")["id"]
    _turn2(db, gid)
    _announcements(db, player_api, gid)
    g = _row(player_api("p1"), gid)
    assert g["waiting_for"] == ["muslim"] and g["my_wait"]["factions"] == ["muslim"]
    assert g["my_wait"]["phase"] == "Diplomacy" and "announcements" in g["my_wait"]["what"] and g["my_wait"]["since"]
    g = _row(player_api("p2"), gid)
    assert g["waiting_for"] == ["muslim"] and g["my_wait"] is None


def test_the_tables_that_wait_for_me_the_longest_first(new_game, player_api, db):
    a, b = new_game("tm")["id"], new_game("tm")["id"]
    for gid in (a, b):
        _turn2(db, gid)
        _announcements(db, player_api, gid)
    db.query(cm.CastleWait).filter_by(game_id=b, faction="muslim", ended_at=None).one().started_at = \
        datetime.now(timezone.utc) - timedelta(days=9000)
    db.commit()
    ids = [x["id"] for x in player_api("p1")("GET", "/games/waiting").json()]
    assert ids.index(b) < ids.index(a)
    out = player_api("p2")("GET", "/games/waiting").json()
    assert not {a, b} & {x["id"] for x in out}
    db.get(cm.CastleGame, b).game_variables = dict(db.get(cm.CastleGame, b).game_variables, castle_end_pending={"why": "x"})
    db.commit()
    assert b not in [x["id"] for x in player_api("p1")("GET", "/games/waiting").json()]       # ended: the moderator's
    assert _row(player_api("p1"), b)["waiting_for"] == ["moderator"]


def test_a_table_that_has_not_moved_since_the_clocks_exist_is_asked_itself(new_game, player_api, db):
    gid = new_game("tm")["id"]
    _turn2(db, gid)
    player_api("p2")("POST", READY.format(gid), json={"faction": "portugal"})
    db.query(cm.CastleWait).filter_by(game_id=gid).delete()
    db.commit()
    g = _row(player_api("p1"), gid)
    assert "muslim" in g["waiting_for"] and g["my_wait"]["since"] is None and "negotiation" in g["my_wait"]["what"]
    assert db.query(cm.CastleWait).filter_by(game_id=gid).count() == 0                          # reading writes nothing


def test_a_game_without_the_sequence_has_neither(new_game, player_api):
    g = _row(player_api("p1"), new_game("pip")["id"])
    assert g["my_wait"] is None and g["waiting_for"] is None


# ── a private card window ────────────────────────────────────────────────────
def _window(db, gid, waiting):
    game = db.get(cm.CastleGame, gid)
    game.game_variables = dict(game.game_variables, tm_engagement={
        "id": 1, "step": "rains", "waiting": waiting, "mover": "muslim", "to": "lisbon", "from": "ceuta"})
    begun = waits.update(db, gid)
    db.commit()
    return begun


def test_a_window_is_told_to_its_own_player_only(new_game, admin_api, player_api, db):
    gid = new_game("tm")["id"]
    _turn2(db, gid)
    begun = _window(db, gid, ["spain"])
    assert [b["faction"] for b in begun] == ["spain"]
    g = _row(player_api("p3"), gid)
    assert g["my_wait"]["phase"] == "Battle" and g["waiting_for"] == []
    assert gid in [x["id"] for x in player_api("p3")("GET", "/games/waiting").json()]
    for n in ("p1", "p2", "p4"):
        g = _row(player_api(n), gid)
        assert g["my_wait"] is None and g["waiting_for"] == []
    every = next(x for x in player_api("p2")("GET", "/games/all").json() if x["id"] == gid)
    assert every["my_wait"] is None and not every["waiting_for"]
    clocks = admin_api("GET", f"/games/{gid}/moderator/clocks").json()
    assert "spain" not in [c["faction"] for c in clocks["current"]]          # the clocks as before
    assert _window(db, gid, ["spain"]) == []                                 # the same wait: nothing new
    _window(db, gid, [])
    assert _row(player_api("p3"), gid)["my_wait"] is None


# ── the push ─────────────────────────────────────────────────────────────────
def test_your_move_once_to_whom_the_table_begins_to_wait_for(new_game, player_api, db, pushes):
    gid = new_game("tm")["id"]
    _turn2(db, gid)
    player_api("p2")("POST", READY.format(gid), json={"faction": "portugal"})
    pushes.clear()
    player_api("p3")("POST", READY.format(gid), json={"faction": "spain"})
    assert not _moves(pushes)                                                 # the others were waited for already
    player_api("p3")("POST", READY.format(gid), json={"faction": "spain", "ready": False})
    player_api("p3")("POST", READY.format(gid), json={"faction": "spain"})
    assert not _moves(pushes)                                                 # their own doing
    player_api("p4")("POST", READY.format(gid), json={"faction": "france"})
    pushes.clear()
    player_api("p1")("POST", f"/games/{gid}/diplomacy/end-round")             # the Muslim's announcements done
    got = _moves(pushes)
    assert [n for n, _p in got] == ["p2"]
    p = got[0][1]
    assert p["title"].startswith("⏳ Your move · ") and p["body"].startswith("Diplomacy: ") and p["url"] == f"/castle/games/{gid}"


def test_the_window_s_push_goes_to_its_player_and_a_failure_blocks_nothing(new_game, player_api, db, pushes, monkeypatch):
    gid = new_game("tm")["id"]
    _turn2(db, gid)
    waits.notify(db, gid, _window(db, gid, ["spain"]), None)
    assert not _moves(pushes)                                                 # not before the commit
    db.commit()
    assert [(n, p["body"]) for n, p in _moves(pushes)] == [("p3", "Battle: an answer in the battle panel")]
    _window(db, gid, [])

    def broken(*a, **k):
        raise RuntimeError("the push service is down")
    other = new_game("tm")["id"]
    _turn2(db, other)
    monkeypatch.setattr(push_dispatcher, "push_your_move", broken)
    _announcements(db, player_api, other)
    player_api("p1")("POST", f"/games/{other}/diplomacy/end-round")
    db.expire_all()
    assert [w.faction for w in db.query(cm.CastleWait).filter_by(game_id=other, ended_at=None)] == ["portugal"]


def test_your_move_in_the_player_s_language(new_game, db, users, pushes, monkeypatch):
    from app import i18n
    gid = new_game("tm")["id"]
    db.query(hm.User).filter_by(id=users["p2"]["id"]).update({"lang_pref": "es"})
    db.commit()
    monkeypatch.setattr(i18n, "text", lambda lang, s, scopes=("site",): f"[{lang}] {s}")
    try:
        db.add(cm.CastleWait(game_id=gid, faction="portugal", phase="Action Phase", what="an impulse: a card, or a pass",
                             started_at=datetime.now(timezone.utc)))
        push_dispatcher.push_your_move(db, db.get(cm.CastleGame, gid), users["p2"]["id"], "Action Phase", "an impulse: a card, or a pass")
        db.commit()
        p = pushes[-1][1]
        assert p["title"].startswith("[es] ⏳ Your move · ") and p["body"] == "[es] Action Phase: [es] an impulse: a card, or a pass"
    finally:
        db.query(hm.User).filter_by(id=users["p2"]["id"]).update({"lang_pref": "en"})
        db.commit()


def test_a_broken_siege_or_a_lost_port_waits_for_who_must_retreat(new_game, player_api, db):
    """15.3, 12.2: the retreat is at once, so the bar names its player; the panel alone was easy to miss."""
    from app.castle import models as cm
    gid = new_game("tm")["id"]
    _turn2(db, gid)
    game = db.get(cm.CastleGame, gid)
    units = [{"kind": "unit", "space": "toro", "ctype": "castile.inf.1", "v": 1, "face": "R"},          # those that have to leave
             {"kind": "unit", "space": "corunna", "ctype": "spain.ns", "v": 1, "face": "S"}]
    for key, row in (("tm_siege_retreats", {"space": "toro", "player": "spain", "powers": ["castile"], "destinations": ["leon", "avila"]}),
                     ("tm_port_retreats", {"space": "corunna", "player": "spain", "power": "spain", "destinations": ["cantabrian", "portuguese"]})):
        game.game_variables = {**game.game_variables, "tm_markers": units, "tm_siege_retreats": [], "tm_port_retreats": [], key: [row]}
        db.commit()
        w = player_api("p1")("GET", f"/games/{gid}/tm/waiting").json()
        assert (w["phase"], w["who"]) == ("Retreat", ["spain"]) and "Sieges panel" in w["what"]

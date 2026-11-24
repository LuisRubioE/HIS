"""A tournament's own points per place (League and Cup Season 1: 7, 4, 2, 1, 0, 0),
substitutions marked as only helping to finish a table, and substitutions in
turn 0 (before the game began)."""
from types import SimpleNamespace as NS

from app import models
from app.auth import hash_password
from app.routers.games import _elo_recipient


def _h(users):
    return {"Authorization": f"Bearer {users['admin']['token']}"}


def _user(db, first, last):
    u = db.query(models.User).filter(models.User.first_name == first, models.User.last_name == last).first()
    if not u:
        u = models.User(first_name=first, last_name=last, email=f"{first}.{last}@points.example".lower().replace(" ", ""),
                        hashed_password=hash_password("x"))
        db.add(u)
        db.flush()
    return u


def _tournament(db, admin, code, season, **kw):
    series = db.query(models.TournamentSeries).filter_by(code=code).first()
    if not series:
        series = models.TournamentSeries(code=code, name=code, game_type="his")
        db.add(series)
        db.flush()
    t = models.Tournament(series_id=series.id, name=f"{code} {season}", season=season, game_type="his",
                          created_by_id=admin, **kw)
    db.add(t)
    db.flush()
    return t


def _game(db, t, admin, code, stage, seats, winner="ottoman"):
    g = models.Game(game_type="his", status=models.GameStatus.completed, created_by_id=admin, tournament_id=t.id,
                    external_id=code, stage=stage, winning_faction=winner, turn_ended=6, is_tournament=True)
    db.add(g)
    db.flush()
    for i, (u, f) in enumerate(zip(seats, models.GAME_FACTIONS["his"])):
        db.add(models.GamePlayer(game_id=g.id, user_id=u.id, faction=f, final_position=i + 1, victory_points=25 - i))
    for u in seats:
        if not db.query(models.TournamentPlayer).filter_by(tournament_id=t.id, user_id=u.id).first():
            db.add(models.TournamentPlayer(tournament_id=t.id, user_id=u.id))
    return g


def test_a_tournament_can_have_its_own_points_per_place(client, users, db):
    admin = users["admin"]["id"]
    t = _tournament(db, admin, "IHISL", 91, format="league")
    ps = [_user(db, "Pts", f"P{i}") for i in range(6)]
    _game(db, t, admin, "X001", "Group 1", ps)
    db.commit()
    h = _h(users)
    pts = lambda: {r["user_id"]: r["points"] for r in client.get(f"/api/tournaments/{t.id}").json()["standings"]}
    assert pts()[ps[0].id] == 10000 and pts()[ps[1].id] == 1000          # the standard table
    assert client.patch(f"/api/tournaments/{t.id}", json={"points": "seven"}, headers=h).status_code == 422
    r = client.patch(f"/api/tournaments/{t.id}", json={"points": "7, 4, 2, 1, 0, 0"}, headers=h)
    assert r.status_code == 200, r.text
    assert client.get(f"/api/tournaments/{t.id}").json()["points"] == "7,4,2,1,0,0"
    p = pts()
    assert [p[u.id] for u in ps] == [7, 4, 2, 1, 0, 0]
    client.patch(f"/api/tournaments/{t.id}", json={"points": ""}, headers=h)
    assert pts()[ps[0].id] == 10000


def test_a_substitute_marked_as_helping_gets_nothing_from_that_table(client, users, db):
    """Daniel Squindo in Cup Season 1: no other table in Round 2, so the rule of
    "a table of their own in the same stage" cannot see it; the mark does. The
    table stays in his Round 2 cell, marked, as the sheet had it."""
    admin = users["admin"]["id"]
    t = _tournament(db, admin, "IHISC", 91, format="cup")
    ps = [_user(db, "Hlp", f"P{i}") for i in range(6)]
    helper = _user(db, "Hlp", "Helper")
    g = _game(db, t, admin, "Y016", "Round 2", ps, winner="ottoman")
    db.commit()
    h = _h(users)
    r = client.post(f"/api/games/{g.id}/substitutions", json={"faction": "protestant", "in_user_id": helper.id,
                                                             "turn": 5, "helped": True}, headers=h)
    assert r.status_code == 200, r.text
    sub = r.json()["substitutions"][0]
    assert sub["helped"] is True and sub["turn"] == 5
    d = client.get(f"/api/tournaments/{t.id}").json()
    row = next(x for x in d["standings"] if x["user_id"] == helper.id)
    assert row["points"] == 0 and row["wins"] == 0
    assert row["cells"]["Round 2"] == "Y016"
    assert row["cell_seats"]["Round 2"][0].get("helped") is True
    # unmarked, the table is theirs (6th place: 0 points, but one game)
    r = client.patch(f"/api/games/{g.id}/substitutions/{sub['id']}", json={"helped": False}, headers=h)
    assert r.status_code == 200 and r.json()["substitutions"][0]["helped"] is False
    player = next(p for p in client.get(f"/api/tournaments/{t.id}").json()["players"] if p["user_id"] == helper.id)
    assert player["games_count"] == 1


def test_a_substitution_in_turn_0_makes_the_newcomer_the_original_player():
    """C025, Cup Season 1: David Garcia withdrew before the Grand Final began and
    Justin Rice played it all; the Hapsburgs did not win, and the rating is Justin's."""
    sub = NS(out_user_id=1, in_user_id=2, turn=0, faction="hapsburg")
    assert _elo_recipient("hapsburg", "ottoman", {"hapsburg": [sub]}, 2) == 2
    sub.turn = 3
    assert _elo_recipient("hapsburg", "ottoman", {"hapsburg": [sub]}, 2) == 1
    # turn 0 then a real substitution: the one who began the game is the original
    later = NS(out_user_id=2, in_user_id=3, turn=4, faction="hapsburg")
    sub.turn = 0
    assert _elo_recipient("hapsburg", "ottoman", {"hapsburg": [sub, later]}, 3) == 2


def test_the_turn_of_a_substitution_can_be_corrected(client, users, db):
    admin = users["admin"]["id"]
    t = _tournament(db, admin, "IHISC", 92, format="cup")
    ps = [_user(db, "Trn", f"P{i}") for i in range(6)]
    newcomer = _user(db, "Trn", "New")
    g = _game(db, t, admin, "Y025", "Final", ps)
    db.commit()
    h = _h(users)
    sub = client.post(f"/api/games/{g.id}/substitutions", json={"faction": "hapsburg", "in_user_id": newcomer.id},
                      headers=h).json()["substitutions"][0]
    r = client.patch(f"/api/games/{g.id}/substitutions/{sub['id']}", json={"turn": 0}, headers=h)
    assert r.status_code == 200 and r.json()["substitutions"][0]["turn"] == 0
    assert client.patch(f"/api/games/{g.id}/substitutions/{sub['id']}", json={"turn": -1}, headers=h).status_code == 422
    rows = {r["user_id"]: r for r in client.get(f"/api/tournaments/{t.id}").json()["standings"]}
    assert rows[ps[1].id]["notes"] == "Left Y025-Hapsburg before it began"
    assert rows[newcomer.id]["notes"] == "Substitution in Y025 before it began"


def test_the_import_gives_a_left_seat_to_the_one_who_helped_finish_it(client, users, db):
    """Cup Season 1 from the sheet snapshot: C016 Protestant, Arnaldo Quagliato left in
    turn 5 and Daniel Squindo helped to finish; C011 Protestant, Brent Celmins quit
    first and Jeff Kane, who took the seat, left in turn 5."""
    admin = users["admin"]["id"]
    t = _tournament(db, admin, "IHISC", 1, format="cup")
    names = {}
    for full in ("Sergi Coma", "Michael Dauer", "Julien Loueillot", "Matthias van Dalen", "Luis Martinez",
                 "Arnaldo Quagliato", "Daniel Squindo", "Nick Vanderslice", "Olivier Barthelemy", "Ryan Irving",
                 "Denis Galesic", "Tasos Manolopoulos", "Jeff Kane", "Brent Celmins"):
        first, last = full.split(" ", 1)
        names[full] = _user(db, first, last)
    n = lambda *xs: [names[x] for x in xs]
    _game(db, t, admin, "C016", "Round 2", n("Sergi Coma", "Michael Dauer", "Julien Loueillot", "Matthias van Dalen",
                                             "Luis Martinez", "Arnaldo Quagliato"))
    _game(db, t, admin, "C011", "Round 2", n("Nick Vanderslice", "Olivier Barthelemy", "Ryan Irving", "Denis Galesic",
                                             "Tasos Manolopoulos", "Jeff Kane"))
    db.commit()
    h = _h(users)
    preview = client.post(f"/api/tournaments/{t.id}/backfill", headers=h).json()
    subs = {(c["target"], c["new"]) for c in preview["changes"] if c["kind"] == "substitution"}
    assert ("C016 protestant", "Arnaldo Quagliato → Daniel Squindo (turn 5), only helped to finish") in subs
    assert ("C011 protestant", "Brent Celmins → Jeff Kane") in subs
    assert not any(x[1].startswith("Jeff Kane →") for x in subs)
    assert any(c["field"] == "points per place" and c["new"] == "7,4,2,1,0,0" for c in preview["changes"])
    assert not any("no substitution of Arnaldo" in w for w in preview["warnings"])
    r = client.post(f"/api/tournaments/{t.id}/backfill", params={"apply": "true"}, headers=h)
    assert r.status_code == 200, r.text
    d = client.get(f"/api/tournaments/{t.id}").json()
    row = next(x for x in d["standings"] if x["user_id"] == names["Daniel Squindo"].id)
    assert row["points"] == 0 and row["cells"]["Round 2"] == "C016"
    again = client.post(f"/api/tournaments/{t.id}/backfill", headers=h).json()
    assert not [c for c in again["changes"] if c["kind"] == "substitution"]

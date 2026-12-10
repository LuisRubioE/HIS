"""Planned tables (the tables of a tournament that are not games yet), the
League outlook, tables only helped, and substitutions recorded after a game."""
from app import models
from app.auth import hash_password, create_access_token


def _h(token):
    return {"Authorization": f"Bearer {token}"}


def _user(db, first, last):
    u = db.query(models.User).filter(models.User.first_name == first, models.User.last_name == last).first()
    if not u:
        u = models.User(first_name=first, last_name=last, email=f"{first}.{last}@planned.example".lower().replace(" ", ""),
                        hashed_password=hash_password("x"))
        db.add(u)
        db.flush()
    return u


def _league_s2(db, admin_id):
    series = db.query(models.TournamentSeries).filter(models.TournamentSeries.code == "IHISL").first()
    if not series:
        series = models.TournamentSeries(code="IHISL", name="IHIS League", game_type="his")
        db.add(series)
        db.flush()
    t = db.query(models.Tournament).filter(models.Tournament.series_id == series.id,
                                           models.Tournament.season == 2).first()
    if not t:
        t = models.Tournament(series_id=series.id, name="IHIS League Season 2", season=2, game_type="his",
                              created_by_id=admin_id)
        db.add(t)
        db.flush()
    return t


def test_planned_tables_are_edited_and_give_way_to_the_game(client, users, db):
    t = _league_s2(db, users["admin"]["id"])
    a, b, c = (_user(db, "Cand", n) for n in ("Alpha", "Beta", "Gamma"))
    db.commit()
    h = _h(users["admin"]["token"])
    body = {"code": "x901", "stage": "Play-In", "seats": [
        {"faction": "ottoman", "user_id": a.id},
        {"faction": "hapsburg", "candidates": [b.id, c.id]},
        {"faction": "england", "label": "Group 2 runner-up"},
    ]}
    r = client.post(f"/api/tournaments/{t.id}/planned", json=body, headers=h)
    assert r.status_code == 201, r.text
    pid = r.json()["id"]
    assert client.post(f"/api/tournaments/{t.id}/planned", json=body, headers=h).status_code == 409
    row = next(x for x in client.get(f"/api/tournaments/{t.id}").json()["schedule"] if x["code"] == "X901")
    assert [s["faction"] for s in row["seats"]][:3] == ["ottoman", "hapsburg", "england"]
    assert [p["user_id"] for p in row["seats"][1]["candidates"]] == [b.id, c.id]
    assert row["seats"][2]["label"] == "Group 2 runner-up"
    # A player cannot edit it
    assert client.put(f"/api/tournaments/{t.id}/planned/{pid}", json=body,
                      headers=_h(users["p1"]["token"])).status_code == 403
    body["seats"][1] = {"faction": "hapsburg", "user_id": b.id, "candidates": [c.id]}
    assert client.put(f"/api/tournaments/{t.id}/planned/{pid}", json=body, headers=h).status_code == 200
    row = next(x for x in client.get(f"/api/tournaments/{t.id}").json()["schedule"] if x["code"] == "X901")
    assert row["seats"][1]["player"]["user_id"] == b.id and row["seats"][1]["candidates"] == []
    # Once a game with that code exists, the plan no longer shows
    g = models.Game(game_type="his", status=models.GameStatus.in_progress, created_by_id=users["admin"]["id"],
                    tournament_id=t.id, external_id="X901")
    db.add(g)
    db.commit()
    codes = [x["code"] for x in client.get(f"/api/tournaments/{t.id}").json()["schedule"]]
    assert codes.count("X901") == 1
    assert client.delete(f"/api/tournaments/{t.id}/planned/{pid}", headers=h).status_code == 204


def test_a_substitution_can_be_recorded_after_the_game(client, users, db):
    h = _h(users["admin"]["token"])
    players = [_user(db, "Sub", f"P{i}") for i in range(6)]
    newcomer = _user(db, "Sub", "Newcomer")
    g = models.Game(game_type="his", status=models.GameStatus.completed, created_by_id=users["admin"]["id"],
                    winning_faction="ottoman", turn_ended=6)
    db.add(g)
    db.flush()
    for i, (u, f) in enumerate(zip(players, models.GAME_FACTIONS["his"])):
        db.add(models.GamePlayer(game_id=g.id, user_id=u.id, faction=f, final_position=i + 1, victory_points=25 - i))
    db.commit()
    r = client.post(f"/api/games/{g.id}/substitutions", json={"faction": "france", "in_user_id": newcomer.id, "turn": 2},
                    headers=h)
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["substitutions"][0]["turn"] == 2
    assert any(p["faction"] == "france" and p["user_id"] == newcomer.id for p in out["players"])
    # and it can be undone
    sub_id = out["substitutions"][0]["id"]
    r = client.delete(f"/api/games/{g.id}/substitutions/{sub_id}", headers=h)
    assert r.status_code == 200 and not r.json()["substitutions"]


def test_the_league_outlook_deals_the_play_in_as_the_sheet_does():
    """With the League Season 2 standings of 24 Nov, the provisional Play-In
    tables come out as in the sheet's own 'Provisional Play-In' boxes."""
    from types import SimpleNamespace
    from app.routers.tournaments import _league_outlook
    G = {
        "Group 1": [("Jamie Lear", 21120), ("Chun Yik Lim", 21111), ("Karel Nejedlik", 21110), ("Joan Robles", 2102),
                    ("Dimitris Paraskevopoulos", 1003), ("Gonzalo Pro", 220)],
        "Group 2": [("Ziemowit Pazderski", 21001), ("Ryan Irving", 12020), ("Aaron Friberg", 12010), ("Justin Rice", 10320),
                    ("Davide Piazzoli", 10212), ("Konstantin Sakaev", 1103)],
        "Group 3": [("Jason Leggett", 22000), ("Michael Dauer", 20102), ("Aaron Lipka", 11120), ("Jeromey Martin", 1202),
                    ("John Riston", 1110), ("Rick Byrens", 21)],
        "Group 4": [("Luis Rubio", 31000), ("David Hood", 12021), ("Mark Greenwood", 11220), ("Peter Tierney", 11100),
                    ("Chihung Lee", 1113), ("Nando Martorana", 212)],
    }
    ids = {}
    tables = []
    for stage, rows in G.items():
        rs = []
        for name, pts in rows:
            ids.setdefault(name, len(ids) + 1)
            rs.append({"user_id": ids[name], "user_name": name, "country": None, "points": pts})
        tables.append({"stage": stage, "rows": rs, "_keys": [(-r["points"],) for r in rs],
                       "games": 6, "completed": 5 if stage == "Group 3" else 6})
    t = SimpleNamespace(players=[], games=[], planned_tables=[
        SimpleNamespace(code="L044", stage="Play-In"), SimpleNamespace(code="L045", stage="Play-In")])
    out = _league_outlook(t, tables)
    names = [{p["user_name"] for p in tb["players"]} for tb in out["playin"]]
    assert out["playin"][0]["code"] == "L044" and out["playin"][0]["provisional"]
    assert names[0] == {"Chun Yik Lim", "Ryan Irving", "Aaron Friberg", "Mark Greenwood", "Peter Tierney", "Jeromey Martin"}
    assert names[1] == {"Michael Dauer", "David Hood", "Karel Nejedlik", "Aaron Lipka", "Justin Rice", "Joan Robles"}
    roles = {p["user_name"]: p["role"] for tb in out["playin"] for p in tb["players"]}
    assert roles["Chun Yik Lim"] == "Best 2nd" and roles["Jeromey Martin"] == "4th 4th" and roles["Karel Nejedlik"] == "Best 3rd"
    final = {f["source"]: f for f in out["final"]}
    assert final["Group 1 Winner"]["confirmed"] and final["Group 1 Winner"]["player"]["user_name"] == "Jamie Lear"
    assert not final["Group 3 Winner"]["confirmed"] and final["Group 3 Winner"]["player"]["user_name"] == "Jason Leggett"
    assert not final["L044 Winner"]["confirmed"] and final["L044 Winner"]["player"] is None


def test_the_play_in_lists_players_in_their_power_choosing_order():
    from types import SimpleNamespace
    from app.routers.tournaments import _league_outlook
    tables = []
    for gi in range(4):
        rows = [{"user_id": gi * 10 + k, "user_name": f"G{gi + 1}P{k + 1}", "country": None, "points": 100 - k * 10 - gi}
                for k in range(6)]
        tables.append({"stage": f"Group {gi + 1}", "rows": rows, "_keys": [(-r["points"],) for r in rows],
                       "games": 6, "completed": 6})
    out = _league_outlook(SimpleNamespace(players=[], games=[], planned_tables=[]), tables)
    for tb in out["playin"]:
        assert [p["pick"] for p in tb["players"]] == [1, 2, 3, 4, 5, 6]
        ranks = [p["role"].split()[1] for p in tb["players"]]
        assert ranks == ["2nd", "2nd", "3rd", "3rd", "4th", "4th"]


def test_a_table_only_helped_to_finish_does_not_count_for_the_tournament():
    """Aaron Friberg and Daniel Hartsig in the Trilogy: each had their own Round 2
    game (T013) and helped to finish T016; T016 gives them no tournament points.
    A volunteer with no other game in that stage (Jamie Lear in the Cup's C013) keeps it."""
    from types import SimpleNamespace as NS
    from app.routers.tournaments import _game_entries, _helped
    done = models.GameStatus.completed

    def game(gid, stage, seats, subs=()):
        return NS(id=gid, stage=stage, status=done, game_type="his", victory_type="standard", winning_faction="ottoman",
                  turn_ended=6, external_id=f"T{gid:03d}",
                  players=[NS(user_id=u, faction=f, final_position=i + 1, victory_points=25 - i)
                           for i, (u, f) in enumerate(seats)],
                  substitutions=[NS(in_user_id=i, out_user_id=o, faction=f, turn=8) for o, i, f in subs])
    F = models.GAME_FACTIONS["his"]
    t13 = game(13, "Round 2", list(zip([1, 2, 3, 4, 5, 6], F)))              # 1 = Friberg, 2 = Hartsig
    t16 = game(16, "Round 2", list(zip([7, 1, 2, 8, 9, 10], F)), subs=[(20, 1, "hapsburg"), (21, 2, "england"),
                                                                         (22, 9, "papacy")])  # 9 had no other game
    t = NS(games=[t13, t16])
    assert _helped(t) == {(16, 1), (16, 2)}
    entries = _game_entries(t)
    assert [e["code"] for e in entries[1]] == ["T013"]
    assert [e["code"] for e in entries[2]] == ["T013"]
    assert [e["code"] for e in entries[9]] == ["T016"]      # a real substitute keeps the table


def test_the_standings_give_no_points_or_games_for_a_table_only_helped(client, users, db):
    """Through the whole tournament page: the helper's points, games and round
    cell come from their own table only."""
    admin = users["admin"]["id"]
    series = db.query(models.TournamentSeries).filter_by(code="IHIST").first() or models.TournamentSeries(
        code="IHIST", name="IHIS Trilogy", game_type="his")
    db.add(series)
    db.flush()
    t = models.Tournament(series_id=series.id, name="Helped test", season=99, game_type="his", created_by_id=admin,
                          format="swiss")
    db.add(t)
    db.flush()
    ps = [_user(db, "Help", f"Q{i}") for i in range(12)]
    F = models.GAME_FACTIONS["his"]

    def game(code, seats):
        g = models.Game(game_type="his", status=models.GameStatus.completed, created_by_id=admin, tournament_id=t.id,
                        external_id=code, stage="Round 2", winning_faction="hapsburg", turn_ended=6, is_tournament=True)
        db.add(g)
        db.flush()
        for i, (u, f) in enumerate(zip(seats, F)):
            db.add(models.GamePlayer(game_id=g.id, user_id=u.id, faction=f, final_position=i + 1, victory_points=25 - i))
        return g
    game("Z013", ps[0:6])                                       # ps[1] wins its own table (hapsburg)
    g16 = game("Z016", [ps[6], ps[1], ps[8], ps[9], ps[10], ps[11]])   # ps[1] helps and "wins" Z016 too
    db.add(models.GameSubstitution(game_id=g16.id, faction="hapsburg", out_user_id=ps[7].id, in_user_id=ps[1].id,
                                   substituted_by_id=admin, seq=1, turn=8))
    for u in ps:
        db.add(models.TournamentPlayer(tournament_id=t.id, user_id=u.id))
    db.commit()
    d = client.get(f"/api/tournaments/{t.id}").json()
    row = next(r for r in d["standings"] if r["user_id"] == ps[1].id)
    assert row["points"] == 1000                        # 2nd in Z013 only; with Z016 it would be 2000
    assert row["cells"]["Round 2"] == "Z013"
    player = next(p for p in d["players"] if p["user_id"] == ps[1].id)
    assert player["games_count"] == 1 and player["wins_count"] == 1


def test_a_waiting_list_player_who_never_played_is_removed_not_disqualified(client, users, db):
    admin = users["admin"]["id"]
    t = _league_s2(db, admin)
    t.status = models.TournamentStatus.in_progress
    w = _user(db, "Wait", "Listed")
    db.add(models.TournamentPlayer(tournament_id=t.id, user_id=w.id, status="waiting"))
    db.commit()
    r = client.delete(f"/api/tournaments/{t.id}/players/{w.id}", headers=_h(users["admin"]["token"]))
    assert r.status_code == 204, r.text
    db.expire_all()
    assert not db.query(models.TournamentPlayer).filter_by(tournament_id=t.id, user_id=w.id).first()


def test_a_planned_table_with_every_player_confirmed_starts_as_the_game(client, users, db):
    """C058, Cup Season 2: the six players are known, and Start turns the plan into
    the game itself, in progress, with its code, stage and moderator."""
    admin = users["admin"]["id"]
    series = db.query(models.TournamentSeries).filter_by(code="IHISC").first() or models.TournamentSeries(
        code="IHISC", name="IHIS Cup", game_type="his")
    db.add(series)
    db.flush()
    t = models.Tournament(series_id=series.id, name="Start test", season=97, game_type="his", created_by_id=admin,
                          format="cup", status=models.TournamentStatus.in_progress)
    db.add(t)
    db.flush()
    ps = [_user(db, "Start", f"P{i}") for i in range(6)]
    F = models.GAME_FACTIONS["his"]
    seats = [{"faction": f, "user_id": u.id, "candidates": [], "label": None} for f, u in zip(F, ps)]
    half = [dict(s, user_id=None, label="Winner of X") if i == 5 else s for i, s in enumerate(seats)]
    pt = models.TournamentPlannedTable(tournament_id=t.id, code="Z058", stage="Round 2b", game_type="his",
                                       moderator_id=admin, note="Good luck", seats=half)
    db.add(pt)
    db.commit()
    h = _h(users["admin"]["token"])
    pid, tid = pt.id, t.id
    url = f"/api/tournaments/{tid}/planned/{pid}/start"
    r = client.post(url, headers=h)
    assert r.status_code == 422 and "protestant" in r.json()["detail"]        # a power still open
    pt.seats = seats
    db.commit()
    assert client.post(url, headers=_h(users["p1"]["token"])).status_code == 403
    r = client.post(url, headers=h)
    assert r.status_code == 201, r.text
    g = r.json()
    assert g["status"] == "in_progress" and g["external_id"] == "Z058"
    assert {(p["faction"], p["user_id"]) for p in g["players"]} == {(f, u.id) for f, u in zip(F, ps)}
    row = next(x for x in client.get(f"/api/tournaments/{tid}").json()["schedule"] if x["code"] == "Z058")
    assert row["status"] == "in_progress" and row["stage"] == "Round 2b"
    db.expire_all()
    assert db.query(models.TournamentPlannedTable).filter_by(id=pid).first() is None
    assert client.post(url, headers=h).status_code == 404                   # nothing left to start

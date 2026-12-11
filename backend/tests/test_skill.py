"""OpenSkill (app/skill.py): the rating the site shows."""
import math

from app import models, skill
from app.auth import create_access_token, hash_password
from app.routers.lobby import _player_meets_criteria
from app.routers.games import _recalculate_ratings_for_game


def _seats(n, powers=None):
    return [(100 + i, (powers or [f"p{i}" for i in range(n)])[i], i + 1) for i in range(n)]


def test_a_first_game_between_newcomers_follows_the_points_table():
    for n in (6, 5, 4):
        e = skill.Engine()
        changes = e.rate(_seats(n))
        before = [b for b, _ in changes]
        after = [a for _, a in changes]
        assert all(abs(b) < 1e-9 for b in before)          # a new player shows 0.0
        assert after[0] > 5                                  # the winner gains clearly
        assert 0 < after[1] < after[0] / 4                   # second: same mu, less sigma
        assert all(a < 0 for a in after[2:])                 # third and below go down
        # mu moves in the proportions of the table
        dmu = [e.players[100 + i][0] - skill.MU0 for i in range(n)]
        k = skill.PLACE_POINTS[n]
        for i in range(n):
            assert math.isclose(dmu[i] * k[0], dmu[0] * k[i], rel_tol=1e-6, abs_tol=1e-9)


def test_place_probabilities_add_up():
    d = skill.place_distribution([0.3, -0.1, 0.0, 0.5, -0.4, 0.2])
    for row in d:
        assert math.isclose(sum(row), 1.0)
    for k in range(6):
        assert math.isclose(sum(row[k] for row in d), 1.0)
    # the strongest seat is the likeliest winner
    assert max(range(6), key=lambda i: d[i][0]) == 3


def test_a_power_that_wins_a_lot_is_learnt_and_its_wins_count_less():
    games = []
    for g in range(60):
        uids = [(g * 7 + i) % 30 for i in range(6)]
        winner = 0 if g % 2 == 0 else 1 + (g // 2) % 5      # "strong" wins half the games
        order = [winner] + [i for i in range(6) if i != winner]
        powers = ["strong", "a", "b", "c", "d", "e"]
        games.append([(uids[i], powers[i], order.index(i) + 1) for i in range(6)])
    final, used, _ = skill.compute(games)
    assert len(used) == 60
    e = skill.Engine({f: (v[0], math.sqrt(v[1])) for f, v in final.powers.items()})
    assert e.powers["strong"][0] > max(e.powers[f][0] for f in "abcde")
    with_strong = e.rate([(900 + i, p, i + 1) for i, p in enumerate(["strong", "a", "b", "c", "d", "e"])])[0]
    e2 = skill.Engine({f: (v[0], math.sqrt(v[1])) for f, v in final.powers.items()})
    with_weak = e2.rate([(900 + i, p, i + 1) for i, p in enumerate(["a", "strong", "b", "c", "d", "e"])])[0]
    assert with_weak[1] > with_strong[1]


def test_games_without_a_full_set_of_places_are_left_out():
    assert not skill.valid_seats([(1, "a", 1), (2, "b", 1), (3, "c", 3), (4, "d", 4)])
    assert not skill.valid_seats([(1, "a", 1), (2, "b", None), (3, "c", 3), (4, "d", 4)])
    assert not skill.valid_seats([(1, "a", 1), (2, "b", 2), (3, "c", 3)])
    assert skill.valid_seats([(1, "a", 2), (2, "b", 1), (3, "c", 4), (4, "d", 3)])


def test_the_site_shows_openskill_in_ranking_profile_and_game(client, users, db):
    players = []
    for i in range(6):
        u = models.User(first_name="Skill", last_name=f"P{i}", email=f"skill.p{i}@skill.example",
                        hashed_password=hash_password("x"))
        db.add(u)
        players.append(u)
    db.flush()
    g = models.Game(game_type="vq", status=models.GameStatus.completed, created_by_id=users["admin"]["id"],
                    winning_faction=models.GAME_FACTIONS["vq"][0], turn_ended=5)
    db.add(g)
    db.flush()
    for i, (u, f) in enumerate(zip(players, models.GAME_FACTIONS["vq"])):
        db.add(models.GamePlayer(game_id=g.id, user_id=u.id, faction=f, final_position=i + 1))
    db.flush()
    _recalculate_ratings_for_game(db, "vq")
    db.commit()

    rows = {r["id"]: r for r in client.get("/api/users/ranking", params={"game": "vq"}).json()}
    winner, last = rows[players[0].id], rows[players[5].id]
    assert winner["skill"] > 0 > last["skill"]
    assert math.isclose(winner["skill"], winner["skill_mu"] - 3 * winner["skill_sigma"])

    prof = client.get(f"/api/users/{players[0].id}/profile", params={"game": "vq"}).json()
    assert prof["skill"]["games"] == 1 and prof["skill"]["rank"] >= 1
    assert prof["recent_games"][0]["skill_before"] == 0
    assert prof["recent_games"][0]["skill_after"] == winner["skill"]

    detail = client.get(f"/api/games/{g.id}").json()
    by_user = {p["user_id"]: p for p in detail["players"]}
    assert by_user[players[0].id]["skill_after"] > 0 > by_user[players[5].id]["skill_after"]

    # A game that is no longer completed takes its OpenSkill with it
    g.status = models.GameStatus.in_progress
    db.flush()
    _recalculate_ratings_for_game(db, "vq")
    db.commit()
    assert db.query(models.SkillGameChange).filter(
        models.SkillGameChange.user_id.in_([u.id for u in players])).count() == 0
    rows = {r["id"]: r for r in client.get("/api/users/ranking", params={"game": "vq"}).json()}
    assert players[0].id not in rows or rows[players[0].id]["skill"] is None


def test_every_rating_on_the_site_is_the_openskill(client, users, db):
    """Ranking order, /me, the members list, the skilled filter, the lobby
    threshold and the admin check all read the OpenSkill, not the Elo."""
    players = []
    for i in range(len(models.GAME_FACTIONS["tm"])):
        u = models.User(first_name="Only", last_name=f"OS{i}", email=f"only.os{i}@skill.example",
                        hashed_password=hash_password("x"))
        db.add(u)
        players.append(u)
    db.flush()
    g = models.Game(game_type="tm", status=models.GameStatus.completed, created_by_id=users["admin"]["id"],
                    winning_faction=models.GAME_FACTIONS["tm"][0], turn_ended=5)
    db.add(g)
    db.flush()
    for i, (u, f) in enumerate(zip(players, models.GAME_FACTIONS["tm"])):
        db.add(models.GamePlayer(game_id=g.id, user_id=u.id, faction=f, final_position=i + 1))
    db.flush()
    _recalculate_ratings_for_game(db, "tm")
    # Turn the Elo upside down: the OpenSkill alone must decide the order.
    for i, u in enumerate(players):
        u.elo_rating_tm = 4000 + 100 * i
    db.commit()
    shown = skill.shown_by_user(db, "tm")

    ranking = client.get("/api/users/ranking", params={"game": "tm"}).json()
    values = [r["skill"] if r["skill"] is not None else 0 for r in ranking]
    assert values == sorted(values, reverse=True)
    ids = [r["id"] for r in ranking]
    assert ids.index(players[0].id) < ids.index(players[-1].id)

    token = create_access_token({"sub": players[0].email, "tv": 0})
    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"}).json()
    assert me["skills"] == {"tm": shown[players[0].id]}
    assert me["skill_ranks"]["tm"]["rank"] == 1 + sum(1 for v in shown.values() if v > shown[players[0].id])

    listed = {u["id"]: u for u in client.get("/api/users/", headers={"Authorization": f"Bearer {token}"}).json()}
    assert listed[players[-1].id]["skills"]["tm"] == shown[players[-1].id]

    # Skilled tables: this game counts only while the threshold is below its weakest player
    weakest = min(shown[u.id] for u in players)
    def total(r):
        return r.json()["total_games"]
    assert total(client.get("/api/stats/tm", params={"skilled": True, "min_rating": weakest - 0.1})) >= 1
    below = total(client.get("/api/stats/tm", params={"skilled": True, "min_rating": weakest + 0.1}))
    allg = total(client.get("/api/stats/tm", params={"skilled": True, "min_rating": weakest - 0.1}))
    assert below == allg - 1

    # A lobby table's minimum is on the OpenSkill scale
    table = models.LobbyTable(game_type="tm", min_rating=1.0)
    assert _player_meets_criteria(table, players[0]) is True
    assert _player_meets_criteria(table, players[-1]) is False

    admin_h = {"Authorization": f"Bearer {users['admin']['token']}"}
    check = client.get("/api/admin/dashboard/overview", headers=admin_h).json()["ratings"]["tm"]
    assert check["rated"] == check["expected"] >= 1
    row = next(u for u in client.get("/api/admin/dashboard/users", headers=admin_h).json() if u["id"] == players[0].id)
    assert row["ratings"] == {"tm": round(shown[players[0].id], 1)}


def test_a_game_in_progress_shows_each_players_current_openskill(client, users, db):
    veteran = models.User(first_name="Old", last_name="Hand", email="old.hand@skill.example",
                          hashed_password=hash_password("x"))
    db.add(veteran)
    db.flush()
    rated = models.SkillRating(user_id=veteran.id, game_type="tm", mu=30.0, sigma=4.0, games=7)
    db.add(rated)
    newcomer = models.User(first_name="New", last_name="Comer", email="new.comer@skill.example",
                           hashed_password=hash_password("x"))
    db.add(newcomer)
    db.flush()
    g = models.Game(game_type="tm", status=models.GameStatus.in_progress, created_by_id=users["admin"]["id"])
    db.add(g)
    db.flush()
    f = models.GAME_FACTIONS["tm"]
    db.add(models.GamePlayer(game_id=g.id, user_id=rated.user_id, faction=f[0]))
    db.add(models.GamePlayer(game_id=g.id, user_id=newcomer.id, faction=f[1]))
    db.commit()
    by_user = {p["user_id"]: p for p in client.get(f"/api/games/{g.id}").json()["players"]}
    assert math.isclose(by_user[rated.user_id]["skill_now"], skill.shown(rated.mu, rated.sigma))
    assert by_user[newcomer.id]["skill_now"] is None

"""TM: the server rolls every die of the rules; the free dice roller is only the
moderator's way out by hand (the owner's question of 14 Dec 2026)."""


def test_only_the_moderator_rolls_freely_in_tm(new_game, admin_api, player_api):
    g = new_game("tm")
    r = player_api("p1")("POST", f"/games/{g['id']}/dice", json={"sides": 6, "count": 2}, ok=False)
    assert r.status_code == 403 and "moderator" in r.json()["detail"]
    assert len(admin_api("POST", f"/games/{g['id']}/dice", json={"sides": 6, "count": 2}).json()["results"]) == 2


def test_other_games_keep_the_free_roller(new_game, player_api):
    g = new_game("ie")
    assert player_api("p1")("POST", f"/games/{g['id']}/dice", json={"sides": 6, "count": 1}).status_code == 200

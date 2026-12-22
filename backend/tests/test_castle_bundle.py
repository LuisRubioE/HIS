"""One trip instead of twenty (castle/bundle.py, 22 Dec 2026): the page's reads in one
answer, after a write or on their own, each made as the browser would make it."""
from urllib.parse import quote

from tests.test_tm_action_undo import _setup
from tests.test_rules_tm_actions import _row


def _hdr(paths):
    return ",".join(quote(p, safe="") for p in paths)


def test_the_bundle_answers_what_each_read_answers(new_game, admin_api, db, client, users):
    gid = _setup(new_game, admin_api, db)
    paths = [f"/games/{gid}", f"/games/{gid}/log", f"/games/{gid}/tm/actions?faction=spain",
             "/games/999999/log", f"/games/{gid}/../{gid}", f"/games/{gid}/live"]
    r = admin_api("GET", f"/games/{gid}/bundle", params={"p": paths})
    got = r.json()["__castle_bundle"]
    assert set(got) == set(paths[:3])                 # another game, a path with .., the stream: left out
    assert got[f"/games/{gid}/log"] == admin_api("GET", f"/games/{gid}/log").json()
    assert got[f"/games/{gid}/tm/actions?faction=spain"] == admin_api("GET", f"/games/{gid}/tm/actions", params={"faction": "spain"}).json()
    assert got[f"/games/{gid}"]["id"] == gid
    assert "server-timing" in r.headers


def test_a_player_reads_through_the_bundle_only_what_they_may_read(new_game, admin_api, db, client, users):
    gid = _setup(new_game, admin_api, db)
    g = admin_api("GET", f"/games/{gid}").json()
    mine = next(p for p in g["players"] if p["user_id"] == users["p1"]["id"])["faction"]
    other = next(p["faction"] for p in g["players"] if p["faction"] and p["faction"] != mine)
    h = {"Authorization": f"Bearer {users['p1']['token']}"}
    own, theirs = f"/games/{gid}/hand?faction={mine}", f"/games/{gid}/hand?faction={other}"
    assert client.get(f"/api/castle{theirs}", headers=h).status_code >= 400
    got = client.get(f"/api/castle/games/{gid}/bundle", params={"p": [own, theirs]}, headers=h).json()["__castle_bundle"]
    assert own in got and theirs not in got
    # no session, nothing
    assert client.get(f"/api/castle/games/{gid}/bundle", params={"p": [own]}).json()["__castle_bundle"] == {}


def test_a_write_answers_with_its_result_and_the_reads_after_it(new_game, admin_api, db, client, users):
    gid = _setup(new_game, admin_api, db)
    m = admin_api("GET", f"/games/{gid}/tm/actions", params={"faction": "spain"}).json()
    sid = _row(m, "regular")["choices"][0]["value"]
    menu = f"/games/{gid}/tm/actions?faction=spain"
    h = {"Authorization": f"Bearer {users['admin']['token']}", "X-Castle-Bundle": _hdr([menu, f"/games/{gid}/log"])}
    r = client.post(f"/api/castle/games/{gid}/tm/actions", params={"faction": "spain"},
                    json={"action": "regular", "choice": sid}, headers=h)
    assert r.status_code == 200 and r.headers.get("x-castle-bundled") == "1"
    body = r.json()
    assert body["__castle_result"]["budget"]["left"] == 3                 # the write's own answer
    assert body["__castle_bundle"][menu]["budget"]["left"] == 3           # read after it, fresh
    assert body["__castle_bundle"][f"/games/{gid}/log"][-1]["action_type"] == "tm_action"
    # a refused write: its error as it is, nothing added
    r = client.post(f"/api/castle/games/{gid}/tm/actions", params={"faction": "spain"},
                    json={"action": "regular", "choice": "nowhere"}, headers=h)
    assert r.status_code == 400 and "__castle_bundle" not in r.text and "x-castle-bundled" not in r.headers
    # without the header, the answer is the plain one
    r = admin_api("POST", f"/games/{gid}/tm/actions/undo", params={"faction": "spain"})
    assert "__castle_result" not in r.json() and "server-timing" in r.headers

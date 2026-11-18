"""An old CASTLE tab may not write (castle/client_version.py).

TM, November 2026: one browser tab, open since before a change in how VP are
counted, and the up-to-date tabs kept overwriting each other's France VP."""
from app.castle import client_version as cv

BROWSER = {"Sec-Fetch-Site": "same-origin", "Sec-Fetch-Mode": "cors"}


def _version():
    import os
    import app.main as main
    return cv.current_version(os.path.join(main.castle_dir, "index.html"))


def test_the_version_is_read_from_index_html():
    v = _version()
    assert v and v.isdigit()


def test_every_castle_answer_carries_the_version(new_game, admin_api):
    g = new_game("tm")
    r = admin_api("GET", f"/games/{g['id']}")
    assert r.headers.get("X-Castle-Version") == _version()


def test_an_old_browser_tab_cannot_write(new_game, admin_api, client, users):
    g = new_game("tm")
    h = {"Authorization": f"Bearer {users['admin']['token']}", **BROWSER}
    path = f"/api/castle/games/{g['id']}/variables"
    body = {"vp": {"france": 99}, "vp_absolute": True}
    for client_version in (None, "1"):      # a tab from before this change, an older tab
        hh = dict(h) if client_version is None else {**h, "X-Castle-Client": client_version}
        r = client.patch(path, json=body, headers=hh)
        assert r.status_code == 409 and r.json()["code"] == "stale_client"
    r = client.patch(path, json=body, headers={**h, "X-Castle-Client": _version()})
    assert r.status_code == 200
    # reads are never refused, whatever the tab's version
    assert client.get(f"/api/castle/games/{g['id']}", headers={**h, "X-Castle-Client": "1"}).status_code == 200


def test_scripts_and_bots_are_not_pages(new_game, admin_api):
    g = new_game("tm")     # admin_api sends no Sec-Fetch-Site: a script, like the playtest bots
    admin_api("PATCH", f"/games/{g['id']}/variables", json={"vp": {"france": 7}, "vp_absolute": True})

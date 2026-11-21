"""The admin dashboard and the activity log: who may read them, what "online"
means, and the log's filters."""
from datetime import datetime, timedelta, timezone

from app import models
from app.audit import log_action


def _h(users, name):
    return {"Authorization": f"Bearer {users[name]['token']}"}


def test_dashboard_is_for_admins_only(client, users):
    assert client.get("/api/admin/dashboard/overview").status_code == 401
    assert client.get("/api/admin/dashboard/overview", headers=_h(users, "p1")).status_code == 403
    assert client.get("/api/admin/dashboard/users", headers=_h(users, "p1")).status_code == 403
    assert client.get("/api/admin/log/", headers=_h(users, "p1")).status_code == 403


def test_a_signed_in_request_marks_last_seen(client, users, db):
    r = client.get("/api/admin/dashboard/overview", headers=_h(users, "admin"))
    assert r.status_code == 200
    me = db.get(models.User, users["admin"]["id"])
    db.refresh(me)
    assert me.last_seen_at is not None
    o = r.json()
    assert o["online_window_minutes"] == 5
    assert "pending" in o and "ratings" in o and "castle" in o


def test_online_is_seen_in_the_last_five_minutes(client, users, db):
    now = datetime.now(timezone.utc)
    p2 = db.get(models.User, users["p2"]["id"])
    p3 = db.get(models.User, users["p3"]["id"])
    p2.last_seen_at = now - timedelta(minutes=2)
    p3.last_seen_at = now - timedelta(minutes=30)
    db.commit()
    rows = {u["id"]: u for u in client.get("/api/admin/dashboard/users", headers=_h(users, "admin")).json()}
    assert rows[p2.id]["online"] is True
    assert rows[p3.id]["online"] is False
    online = {p["id"] for p in client.get("/api/admin/dashboard/overview", headers=_h(users, "admin")).json()["online"]}
    assert p2.id in online and p3.id not in online


def test_log_filters(client, users, db):
    admin = db.get(models.User, users["admin"]["id"])
    tag = "zzlogtest"
    log_action(db, admin, f"Created tournament '{tag} A'", "tournament", 901)
    log_action(db, admin, f"Created game {tag} B", "game", 902)
    log_action(db, None, f"Asked to join the federation ({tag})", "pending_registration", 903, actor_name="New Person")
    db.commit()
    h = _h(users, "admin")

    def get(**params):
        r = client.get("/api/admin/log/", params={"q": tag, **params}, headers=h)
        assert r.status_code == 200, r.text
        return r.json()

    assert get()["total"] == 3
    assert [e["entity_id"] for e in get(kind="tournament")["entries"]] == [901]
    only_system = get(actor=0)["entries"]
    assert [e["user_name"] for e in only_system] == ["New Person"]
    assert get(actor=admin.id)["total"] == 2
    page = get(limit=1)
    assert page["total"] == 3 and len(page["entries"]) == 1
    tomorrow = (datetime.now(timezone.utc) + timedelta(days=1)).date().isoformat()
    assert get(since=tomorrow)["total"] == 0
    facets = client.get("/api/admin/log/facets", headers=h).json()
    assert facets["kinds"]["tournament"] >= 1 and any(a["id"] == 0 for a in facets["actors"])

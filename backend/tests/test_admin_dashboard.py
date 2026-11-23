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
    p4 = db.get(models.User, users["p4"]["id"])
    log_action(db, admin, "Created tournament 'zz A'", "tournament", 901)
    log_action(db, admin, "Changed p4's flag", "user", p4.id, event="flag_changed",
               details={"field": "country", "from": None, "to": "PT"})
    log_action(db, None, "Asked to join (zz)", "pending_registration", 903, actor_name="New Person",
               event="registration_requested", details={"by": "self"})
    db.commit()
    h = _h(users, "admin")

    def get(**params):
        r = client.get("/api/admin/log/", params=params, headers=h)
        assert r.status_code == 200, r.text
        return r.json()

    flags = get(type="flag_changed")["entries"]
    assert flags[0]["subject"]["name"] == p4.display_name and flags[0]["details"]["to"] == "PT"
    assert flags[0]["actor"]["id"] == admin.id
    assert any(e["subject"] and e["subject"]["id"] == 901 for e in get(type="tournament")["entries"])
    assert all(e["subject"]["id"] == p4.id for e in get(user=str(p4.id))["entries"])
    assert all(e["subject"]["id"] == p4.id for e in get(user=p4.email)["entries"])
    sys_rows = get(actor="system")["entries"]
    assert sys_rows and all(e["actor"] is None for e in sys_rows)
    page = get(limit=1)
    assert len(page["entries"]) == 1 and page["has_more"] is True
    tomorrow = (datetime.now(timezone.utc) + timedelta(days=1)).date().isoformat()
    assert get(**{"from": tomorrow})["total"] == 0


def test_an_admin_edit_is_logged_field_by_field(client, users, db):
    h = _h(users, "admin")
    p5 = users["p5"]["id"]
    r = client.put(f"/api/users/{p5}", json={"role": "moderator", "phone": "+34 600 000 000", "is_active": False}, headers=h)
    assert r.status_code == 200, r.text
    d = client.get(f"/api/admin/dashboard/users/{p5}", headers=h).json()
    events = {e["event"]: e["details"] for e in d["edits"]}
    assert events["role_changed"] == {"field": "role", "from": "player", "to": "moderator"}
    assert events["profile_edited"]["field"] == "phone"
    assert "suspended" in events
    assert d["user"]["role"] == "moderator" and d["user"]["is_active"] is False
    client.put(f"/api/users/{p5}", json={"role": "player", "is_active": True}, headers=h)

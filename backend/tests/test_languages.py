"""The member's language (users.lang_pref): kept on the account, used for the pushes and the
emails. The dictionaries here are small ones made for the test; the texts and the cases of the
translator are those of scripts/i18n/engine.test.js, for app/i18n.py follows the same rules."""
import json

import pytest
import sqlalchemy as sa

from app import email_texts, email_utils, i18n, models as hm, push_utils
from app.castle import models as cm, push_dispatcher
from app.database import engine

DICT = {
    "Turn {0}": "Turno {0}", "France": "Francia", "uncontrolled": "sin control",
    "the port is blockaded": "el puerto está bloqueado",
    "{0} placed influence in {1}": "{0} colocó influencia en {1}", "{0} card{1} left": "Queda{1?n|} {0} carta{1?s|}",
    "Now <1>{0}</1> plays <2>{1}</2>": "<2>{1}</2>: juega <1>{0}</1>", "{0} and {1}": "{0} y {1}", "Pass": "Pasar",
    "Lost {0} CP": "{0} CP perdidos",
}


@pytest.fixture()
def book():
    b = i18n.Book()
    b.add(DICT)
    return b


@pytest.fixture()
def dictionaries(tmp_path, monkeypatch):
    """write("es", "tm", {...}) → a dictionary file app/i18n.py reads."""
    monkeypatch.setattr(i18n, "DIR", str(tmp_path))
    monkeypatch.setattr(i18n, "_books", {})

    def write(lang, scope, d):
        (tmp_path / lang).mkdir(exist_ok=True)
        (tmp_path / lang / f"{scope}.json").write_text(d if isinstance(d, str) else json.dumps(d), encoding="utf-8")
    return write


@pytest.fixture()
def member(db, users):
    """p1, with no language chosen before and after."""
    def put(v):
        db.query(hm.User).filter(hm.User.id == users["p1"]["id"]).update({"lang_pref": v})
        db.commit()
    put(None)
    yield put
    put(None)


@pytest.fixture()
def sent(db, users, monkeypatch):
    """The payloads of the pushes to p1's phone."""
    out = []
    monkeypatch.setattr(push_utils, "is_configured", lambda: True)
    monkeypatch.setattr(push_dispatcher, "is_configured", lambda: True)
    monkeypatch.setattr(push_utils, "_send_one", lambda sub, payload: (out.append(payload) or True, 201))
    sub = hm.PushSubscription(user_id=users["p1"]["id"], endpoint="https://push.invalid/lang", p256dh_key="k", auth_key="a")
    db.add(sub)
    db.commit()
    yield out
    db.delete(sub)
    db.commit()


# ── the translator ───────────────────────────────────────────────────────────

@pytest.mark.parametrize("en,es", [
    (" France ", " Francia "),
    ("Turn 4", "Turno 4"),
    ("France placed influence in Morocco", "Francia colocó influencia en Morocco"),
    ("3 cards left", "Quedan 3 cartas"),
    ("1 card left", "Queda 1 carta"),
    ("The port is blockaded.", "El puerto está bloqueado."),
    ("⚠ Turn 2: uncontrolled · France", "⚠ Turno 2: sin control · Francia"),
    ("France and Lost 2 CP", "Francia y 2 CP perdidos"),
    ("Turn 2. Pass", "Turno 2. Pasar"),
    ("Something else entirely", "Something else entirely"),
    ("\ue002Pass\ue003", "\ue002Pass\ue003"),
    ("", ""),
])
def test_whole_texts_patterns_and_what_fills_them(book, en, es):
    assert book.text(en) == es


def test_names_stay_as_they_are(book):
    book.names.add("France Dupont")
    assert book.text("France Dupont") == "France Dupont"


def test_tags_keep_their_numbers(book):
    assert book.whole("Now <3>France</3> plays <4>x <5>y</5></4>") == "<4>x <5>y</5></4>: juega <3>Francia</3>"


def test_a_games_dictionary_goes_first(dictionaries):
    dictionaries("es", "castle", {"Pass": "Pasar", "Turn {0}": "Turno {0}"})
    dictionaries("es", "tm", {"Pass": "Paso", "Turn {0}": "Vuelta {0}"})
    assert i18n.text("es", "Pass · Turn 2", i18n.castle_scopes("tm")) == "Paso · Vuelta 2"
    assert i18n.text("es", "Pass · Turn 2", i18n.castle_scopes("ie")) == "Pasar · Turno 2"


def test_english_when_there_is_nothing_or_it_breaks(dictionaries):
    assert i18n.text("es", "Pass") == "Pass"                      # no file
    dictionaries("zh", "site", "{ not json")
    assert i18n.text("zh", "Pass") == "Pass"
    dictionaries("es", "castle", {"Pass": "Pasar"})
    for lang in (None, "en", "fr", ""):
        assert i18n.text(lang, "Pass", ("castle",)) == "Pass"


# ── the preference ───────────────────────────────────────────────────────────

def test_the_language_is_empty_until_chosen_and_shared_by_both_pages(client, users, player_api, member):
    p1, h = player_api("p1"), {"Authorization": f"Bearer {users['p1']['token']}"}
    hub = lambda: client.get("/api/auth/me", headers=h).json()["lang_pref"]      # noqa: E731
    assert p1("GET", "/me").json()["lang_pref"] is None and hub() is None
    assert p1("PUT", "/me/lang", json={"lang_pref": "es"}).json() == {"lang_pref": "es"}
    assert p1("GET", "/me").json()["lang_pref"] == "es" and hub() == "es"
    r = client.patch("/api/users/me/profile", headers=h, json={"lang_pref": "zh"})
    assert r.status_code == 200 and r.json()["lang_pref"] == "zh"
    assert p1("GET", "/me").json()["lang_pref"] == "zh"
    # another change of the profile leaves it, and "en" is a choice like the others
    client.patch("/api/users/me/profile", headers=h, json={"theme_pref": "auto"})
    assert hub() == "zh"
    client.patch("/api/users/me/profile", headers=h, json={"lang_pref": "en"})
    assert hub() == "en"
    assert p1("PUT", "/me/lang", json={"lang_pref": "fr"}, ok=False).status_code == 422
    assert client.patch("/api/users/me/profile", headers=h, json={"lang_pref": "fr"}).status_code == 422
    assert hub() == "en"


def test_the_columns_may_be_empty(client):
    for t in ("users", "pending_registrations"):
        col = {c["name"]: c for c in sa.inspect(engine).get_columns(t)}["lang_pref"]
        assert col["nullable"] and col["default"] is None


def test_the_migration_adds_and_removes_the_columns(monkeypatch):
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from tests.test_migrations import _script
    mod = _script().get_revision("0014_users_lang_pref").module
    e = sa.create_engine("sqlite://")
    with e.begin() as conn:
        for t in mod.TABLES:
            conn.execute(sa.text(f"CREATE TABLE {t} (id INTEGER PRIMARY KEY)"))
            conn.execute(sa.text(f"INSERT INTO {t} VALUES (1)"))
        monkeypatch.setattr(mod, "op", Operations(MigrationContext.configure(conn)))
        mod.upgrade()
        mod.upgrade()
        assert [conn.execute(sa.text(f"SELECT lang_pref FROM {t}")).scalar_one() for t in mod.TABLES] == [None, None]
        mod.downgrade()
        assert all([c["name"] for c in sa.inspect(conn).get_columns(t)] == ["id"] for t in mod.TABLES)


# ── the pushes ───────────────────────────────────────────────────────────────

def _push(db, users, game_id, kind, data):
    game = db.get(cm.CastleGame, game_id)
    last = max((e.sequence_number for e in game.action_logs), default=0)
    entry = cm.CastleActionLog(game_id=game_id, action_type=kind, action_data=data, user_name="France Dupont",
                               turn_number=1, sequence_number=last + 1)
    db.add(entry)
    db.flush()
    push_dispatcher.dispatch_castle_push(db, game, entry, users["p2"]["id"])
    db.commit()


def test_a_push_in_spanish_and_the_english_for_the_rest(new_game, db, users, member, sent, dictionaries):
    gid = new_game("tm")["id"]
    sent.clear()
    dictionaries("es", "castle", {"{0} passed their turn": "{0} pasó", "France": "Francia", "{0} announces: {1}": "{0} anuncia: {1}",
                                  "📰 Headlines revealed": "📰 Titulares revelados", "Pass": "Pasar"})
    dictionaries("es", "cards-tm", {"Boabdil": "Boabdil el Chico"})
    dictionaries("es", "tm", {"{0} discarded: {1}{2}": "{0} descartó: {1}{2}"})
    bodies = lambda: [x["body"] for x in sent]      # noqa: E731
    lines = [("player_passed", {"faction": "france"}), ("discard_from_hand", {"faction": "france", "card_name": "Boabdil", "notes": "Pass, France"}),
             ("message", {"text": "Pass: France passed their turn"}), ("message", {"faction": "france", "text": "Pass"}),
             ("headlines_revealed", {"order": [{"rank": 1, "faction": "france"}]})]
    english = [push_dispatcher._describe(k, d, "France Dupont") for k, d in lines]
    for lang in (None, "en"):
        member(lang)
        sent.clear()
        for k, d in lines:
            _push(db, users, gid, k, d)
        assert bodies() == english
    member("es")
    sent.clear()
    for k, d in lines:
        _push(db, users, gid, k, d)
    assert bodies()[:4] == ["[FRANCIA] pasó", "[FRANCIA] descartó: Boabdil el Chico — Pass, France",
                            "💬 [France Dupont]: Pass: France passed their turn", "💬 [FRANCIA]: Pass"]
    assert bodies()[4].startswith("📰 Titulares revelados\n  #1 FRANCIA")
    assert all(x["title"] == f"CASTLE — {db.get(cm.CastleGame, gid).name}" for x in sent)


def test_a_push_goes_in_english_when_the_translation_fails(new_game, db, users, member, sent, dictionaries, monkeypatch):
    gid = new_game("tm")["id"]
    member("es")
    sent.clear()
    dictionaries("es", "castle", "not json")
    _push(db, users, gid, "player_passed", {"faction": "france"})

    def broken(*a, **k):
        raise RuntimeError("no")
    monkeypatch.setattr(push_dispatcher, "_describe_in", broken)
    _push(db, users, gid, "player_passed", {"faction": "france"})
    monkeypatch.setattr(i18n, "text", broken)
    push_utils.send_push_to_user(db, users["p1"]["id"], "Title", "Body")
    assert [x["body"] for x in sent] == ["[FRANCE] passed their turn"] * 2 + ["Body"]


def test_the_journal_stays_in_english(new_game, db, admin_api, member, sent, dictionaries):
    gid = new_game("tm")["id"]
    sent.clear()
    dictionaries("es", "castle", {"{0} rolled {1}d{2}: {3}": "{0} tiró {1}d{2}: {3}"})
    member("es")
    admin_api("POST", f"/games/{gid}/dice", json={"sides": 6, "count": 1, "comment": "hello"})
    assert " tiró 1d6: " in sent[-1]["body"] and sent[-1]["body"].endswith("— hello")
    row = db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type="dice_roll").one()
    assert "tir" not in json.dumps(row.action_data)


def test_the_hubs_test_push(client, users, member, sent, dictionaries):
    dictionaries("es", "site", {"Here I Stand — test": "Here I Stand — prueba"})
    member("es")
    r = client.post("/api/push/test", headers={"Authorization": f"Bearer {users['p1']['token']}"})
    assert r.json() == {"delivered": 1}
    assert sent[-1]["title"] == "Here I Stand — prueba" and sent[-1]["body"].startswith("If you can read this")


# ── the emails ───────────────────────────────────────────────────────────────

@pytest.fixture()
def mails(monkeypatch):
    out = []
    monkeypatch.setenv("RESEND_API_KEY", "test")
    monkeypatch.setenv("RESEND_FROM", "noreply@example.com")
    monkeypatch.setattr(email_utils, "_send_via_resend", lambda *a: out.append(a[2:]) or True)
    return out


def test_both_emails_in_each_language(mails):
    want = {None: ("Here I Stand – Password Reset", "Welcome to the IHISF Community Hub", "Hi Ann,"),
            "fr": ("Here I Stand – Password Reset", "Welcome to the IHISF Community Hub", "Hi Ann,"),
            "es": ("Here I Stand – Restablecer la contraseña", "Te damos la bienvenida al portal de la comunidad IHISF", "Hola, Ann:"),
            "zh": ("Here I Stand – 重置密码", "欢迎加入 IHISF 社区", "Ann，你好：")}
    for lang, (reset, welcome, hi) in want.items():
        mails.clear()
        assert email_utils.send_password_reset_email("a@example.com", "TOK", "Ann", lang)
        assert email_utils.send_welcome_email("a@example.com", "Ann", "https://example.com/x", lang)
        assert [m[1] for m in mails] == [reset, welcome]
        assert all(m[2].startswith(hi) and "{" not in m[2] and "{name}" not in m[3] for m in mails)
        assert "reset_token=TOK" in mails[0][2] and "reset_token=TOK" in mails[0][3]
        if lang == "zh":        # nothing left in English but names and the style
            assert not [w for w in ("password", "link", "approved", "Click", "account") if any(w in m[2] or f">{w}" in m[3] for m in mails)]


def test_the_two_tables_have_the_same_texts():
    src = open(email_texts.__file__, encoding="utf-8").read().split("def _texts(")[1]
    assert set(email_texts._TEXTS["es"]) == set(email_texts._TEXTS["zh"])
    for en in email_texts._TEXTS["es"]:
        assert en in src, f"no template has this text any more: {en}"


def test_the_reset_link_goes_in_the_accounts_language(client, db, users, mails):
    h = {"Authorization": f"Bearer {users['admin']['token']}"}
    email = "lang-reset@example.com"          # the addresses of the seeded users are not valid ones
    r = client.post("/api/users/", headers=h, json={"first_name": "Lang", "last_name": "Reset", "email": email, "password": "secret-123"})
    assert r.status_code == 201, r.text
    for lang, subject in (("es", "Here I Stand – Restablecer la contraseña"), (None, "Here I Stand – Password Reset")):
        db.query(hm.User).filter_by(email=email).update({"lang_pref": lang})
        db.commit()
        assert client.post("/api/auth/forgot-password", json={"email": email}).status_code == 200
        assert mails[-1][1] == subject


def test_a_registration_carries_the_language_to_the_account_and_the_welcome(client, db, users, mails):
    h = {"Authorization": f"Bearer {users['admin']['token']}"}
    for lang, last, subject in (("es", "Uno", "Te damos la bienvenida al portal de la comunidad IHISF"),
                                ("zh", "Tres", "欢迎加入 IHISF 社区"),
                                ("en", "Cuatro", "Welcome to the IHISF Community Hub"),
                                (None, "Dos", "Welcome to the IHISF Community Hub")):
        email = f"lang-{last.lower()}@example.com"
        body = {"first_name": "Lang", "last_name": last, "email": email, "phone": "+34 600 000 000"}
        r = client.post("/api/registrations/", json={**body, **({"lang_pref": lang} if lang else {})})
        assert r.status_code < 300, r.text
        reg = db.query(hm.PendingRegistration).filter_by(email=email).one()
        r = client.post(f"/api/admin/registrations/{reg.id}/review", headers=h, json={"action": "approve"})
        assert r.status_code == 200, r.text
        assert mails[-1][1] == subject
        assert db.query(hm.User).filter_by(email=email).one().lang_pref == lang


def test_a_registration_with_another_language_is_refused(client, db, users):
    body = {"first_name": "Lang", "last_name": "Bad", "email": "lang-bad@example.com", "phone": "+34 600 000 000"}
    for bad in ("fr", "", "ES"):
        assert client.post("/api/registrations/", json={**body, "lang_pref": bad}).status_code == 422
    assert not db.query(hm.PendingRegistration).filter_by(email=body["email"]).count()


def test_a_long_text_is_quick():
    """A long journal line once kept the matcher busy for minutes (exponential backtracking)."""
    import time
    b = i18n.Book()
    b.add({f"{{0}} moves {{1}} to {{2}}, and {{3}} takes part {n} of {{4}}": "{0} {1} {2} {3} {4}" for n in range(200)})
    t = time.monotonic()
    b.text("France moves an army to Milan, and nobody takes part 7 in it; " * 60)
    assert time.monotonic() - t < 2


def test_the_server_translates_as_the_pages_do():
    """The two Books (i18n.py, i18n.js) on some 1,500 texts of the real dictionaries."""
    import pathlib
    import shutil
    import subprocess
    if not shutil.which("node"):
        pytest.skip("node is not here")
    js = pathlib.Path(__file__).parents[2] / "scripts" / "i18n" / "parity.js"
    rows = json.loads(subprocess.run(["node", str(js)], capture_output=True, check=True, timeout=60).stdout)
    other = [(s, page) for g, s, page in rows if i18n.book("es", i18n.castle_scopes(g)).text(s) != page]
    assert len(rows) > 1000 and len(other) <= len(rows) // 200, other[:5]      # (two texts equally good: either)

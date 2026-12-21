"""TM and IE: the card catalogues kept in the code (castle/catalog_code.py; the owner's
decision of 21 Dec 2026), all but the texts. They are written into castle_cards at
start; the CSV import changes only their texts; the delete refuses them."""
import io
import json
import os

from app.castle import catalog_code as CC
from app.castle import models as cm
from app.castle.routers.cards import row_fields
from app.database import SessionLocal

HERE = os.path.dirname(__file__)


def test_every_row_reads_and_ids_are_unique():
    for g in CC.CODED:
        rows = CC.rows(g)
        ids = [r["card_natural_id"] for r in rows]
        assert len(ids) == len(set(ids)) and all(i.startswith(g.upper() + "-") for i in ids)
        for r in rows:
            row_fields(r)                                   # the import's own checks
    tm = {r["card_natural_id"]: r for r in CC.rows("tm")}
    assert tm["TM-062"]["ops_value"] == "4" and tm["TM-084"]["ops_value"] == "4"     # Witchcraft, Nasrid Raids
    # no card text in this public repository
    assert not any(r.get("description") for g in CC.CODED for r in CC.rows(g))


def test_the_rules_data_agrees_with_the_catalogue():
    """The tests' card lists (numbers only) say what the code's catalogue says."""
    for g in CC.CODED:
        code = {r["card_natural_id"]: r for r in CC.rows(g)}
        data = json.load(open(os.path.join(HERE, f"data_{g}_catalog.json"), encoding="utf-8"))["cards"]
        for c in data:
            r = code[c["card_natural_id"]]
            assert int(r["ops_value"]) == c["ops_value"], c["card_natural_id"]
            if c.get("available_from_turn") is not None:
                assert int(r["available_from_turn"]) == c["available_from_turn"], c["card_natural_id"]


def test_sync_writes_the_catalogue_and_keeps_the_rest():
    db = SessionLocal()
    try:
        before = {c.card_natural_id for c in db.query(cm.CastleCard).filter_by(game_type_code="tm")}
        added, updated, extra = CC.sync(db, "tm")
        db.flush()
        n = len(CC.rows("tm"))
        assert added + updated <= n and added == len({r["card_natural_id"] for r in CC.rows("tm")} - before)
        assert set(extra) == before - {r["card_natural_id"] for r in CC.rows("tm")}    # left alone
        w = db.query(cm.CastleCard).filter_by(game_type_code="tm", card_natural_id="TM-062").one()
        assert w.ops_value == 4
        assert CC.sync(db, "tm")[:2] == (0, 0)                                          # a second time: nothing
    finally:
        db.rollback()
        db.close()


def test_the_import_changes_only_the_texts_and_the_delete_refuses(admin_api, db):
    nid = "TM-500"                                  # a card of the tests' catalogue
    card = db.query(cm.CastleCard).filter_by(game_type_code="tm", card_natural_id=nid).one()
    ops = card.ops_value
    csv_ = f"card_natural_id,name,description,ops_value\n{nid},Renamed,\"New text\nline two\",9\nTM-NOPE,x,y,1\n"
    r = admin_api.c.post("/api/castle/admin/cards/import", data={"game_type_code": "tm"},
                         files={"file": ("x.csv", io.BytesIO(csv_.encode()), "text/csv")}, headers=admin_api.h)
    assert r.status_code == 200, r.text
    assert r.json()["updated"] == 1 and "TM-NOPE" in r.json()["errors"][0]
    db.expire_all()
    card = db.query(cm.CastleCard).filter_by(game_type_code="tm", card_natural_id=nid).one()
    assert card.description == "New text\nline two" and card.ops_value == ops and card.name != "Renamed"
    r = admin_api.c.post("/api/castle/admin/cards/import", data={"game_type_code": "ie"},
                         files={"file": ("x.csv", io.BytesIO(b"card_natural_id,name\nIE-500,x\n"), "text/csv")},
                         headers=admin_api.h)
    assert r.status_code == 422                     # no text column: nothing to import
    for g in ("tm", "ie"):
        r = admin_api("DELETE", f"/admin/cards/{g}/{g.upper()}-500", ok=False)
        assert r.status_code == 400

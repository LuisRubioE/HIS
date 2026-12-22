"""TM and IE: the card catalogues kept in the code (castle/catalog_code.py; the owner's
decision of 21 Dec 2026), the texts included (22 Dec 2026). They are written into
castle_cards at start; the CSV import and the delete refuse them."""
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
    # every card has its text (the owner, 22 Dec 2026), with the fixes checked against the cards
    assert all(r.get("description") for g in CC.CODED for r in CC.rows(g))
    assert "Player Card" in tm["TM-011"]["description"] and "Plater" not in tm["TM-011"]["description"]
    ie = {r["card_natural_id"]: r for r in CC.rows("ie")}
    assert ie["IE-101"]["description"].startswith("Increase the WTT by 1")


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
        assert w.description == next(r["description"] for r in CC.rows("tm") if r["card_natural_id"] == "TM-062")
        assert CC.sync(db, "tm")[:2] == (0, 0)                                          # a second time: nothing
    finally:
        db.rollback()
        db.close()


def test_the_import_and_the_delete_refuse(admin_api, db):
    for g in ("tm", "ie"):
        csv_ = f"card_natural_id,name,description\n{g.upper()}-500,x,\"New text\"\n"
        r = admin_api.c.post("/api/castle/admin/cards/import", data={"game_type_code": g},
                             files={"file": ("x.csv", io.BytesIO(csv_.encode()), "text/csv")}, headers=admin_api.h)
        assert r.status_code == 400 and "defined in the code" in r.text
        r = admin_api("DELETE", f"/admin/cards/{g}/{g.upper()}-500", ok=False)
        assert r.status_code == 400

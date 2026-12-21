"""
CASTLE card catalogue — admin CSV import and public card listing.
"""
import csv
import io
from typing import List, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy.orm import Session

from ...database import get_db
from ... import models as his_models
from ..auth import get_castle_user
from .. import models as castle_models, commands
from ..schemas import CastleCardOut, CastleImportResult

router = APIRouter(prefix="/api/castle", tags=["castle-cards"])

VALID_DECK_TYPES   = {"main", "treasures", "naval", "caravan", "ng", "gw",
                      # Castles of Sand (games/cos/decks.py)
                      "response", "levant", "eastern", "southern", "western", "title", "faction"}
VALID_AFTER_EVENT  = {"discard", "remove", "sometimes", "active_discard"}
VALID_CARD_TYPES   = {"home", "mandatory", "event", "response", "combat",
                      "treasure", "naval", "caravan", "cp", "objective"}


# ── Helpers ───────────────────────────────────────────────────────────────────

def _bool(val: str) -> bool:
    return str(val).strip().upper() in ("TRUE", "1", "YES")


def _int(val: str, default: int) -> int:
    s = str(val).strip()
    if not s:
        return default
    try:
        return int(s)
    except ValueError:
        raise ValueError(f"Expected integer, got: {val!r}")


def _opt_int(val: str) -> Optional[int]:
    s = str(val).strip()
    if not s:
        return None
    try:
        return int(s)
    except ValueError:
        raise ValueError(f"Expected integer or empty, got: {val!r}")


def _opt_str(val: str) -> Optional[str]:
    s = str(val).strip()
    return s or None


def _opt_multiline(val: str) -> Optional[str]:
    """Like _opt_str, but preserves internal line breaks (normalising CRLF/CR
    to LF). Card descriptions may contain newlines that are semantically
    important — e.g. an 'OR' whose two options are split across lines — so the
    UI renders them with white-space: pre-wrap and must receive clean \\n."""
    if val is None:
        return None
    s = str(val).replace("\r\n", "\n").replace("\r", "\n").strip()
    return s or None


def row_fields(row: dict) -> dict:
    """The catalogue fields of one row (CSV columns; the code's catalogues use the same)."""
    name = str(row.get("name", "") or "").strip()
    if not name:
        raise ValueError("name is required")
    deck_type = (_opt_str(row.get("deck_type", "main")) or "main").lower()
    if deck_type not in VALID_DECK_TYPES:
        raise ValueError(f"deck_type must be one of {sorted(VALID_DECK_TYPES)}")

    after_event = (_opt_str(row.get("after_event_action", "discard")) or "discard").lower()
    if after_event not in VALID_AFTER_EVENT:
        raise ValueError(f"after_event_action must be one of {sorted(VALID_AFTER_EVENT)}")

    card_type = _opt_str(row.get("type", ""))
    if card_type:
        card_type = card_type.lower()
        if card_type not in VALID_CARD_TYPES:
            raise ValueError(f"type must be one of {sorted(VALID_CARD_TYPES)}")

    # Derive legacy booleans from card_type for backward compat
    is_home     = card_type == "home" if card_type else _bool(row.get("is_home_card", "FALSE"))
    is_mandatory = card_type == "mandatory" if card_type else _bool(row.get("mandatory_event", "FALSE"))

    # PIP aligned cards: optional faction code (stored lowercase).
    aligned = _opt_str(row.get("aligned_faction", ""))
    aligned_faction = aligned.lower() if aligned else None

    return dict(
        name                = name,
        description         = _opt_multiline(row.get("description", "")),
        card_type           = card_type,
        deck_type           = deck_type,
        ops_value           = _int(row.get("ops_value", "0"), 0),
        ops_value_headline  = _opt_int(row.get("ops_value_headline", "")),
        is_home_card        = is_home,
        home_card_faction   = _opt_str(row.get("home_card_faction", "")),
        home_card_condition = _opt_str(row.get("home_card_condition", "")),
        available_from_turn = _int(row.get("available_from_turn", "1"), 1),
        available_condition = _opt_str(row.get("available_condition", "")),
        after_event_action  = after_event,
        mandatory_event     = is_mandatory,
        aligned_faction     = aligned_faction,
    )


# ── Endpoints ─────────────────────────────────────────────────────────────────

@router.get("/cards", response_model=List[CastleCardOut])
def list_cards(
    game_type: str,
    db: Session = Depends(get_db),
    _: his_models.User = Depends(get_castle_user),
):
    return (
        db.query(castle_models.CastleCard)
        .filter(castle_models.CastleCard.game_type_code == game_type)
        .order_by(
            castle_models.CastleCard.deck_type,
            castle_models.CastleCard.card_natural_id,
        )
        .all()
    )


# The columns of the import CSV, in the order the export writes them.
EXPORT_COLUMNS = ("card_natural_id", "name", "description", "type", "deck_type", "ops_value", "ops_value_headline",
                  "is_home_card", "home_card_faction", "home_card_condition", "available_from_turn",
                  "available_condition", "after_event_action", "mandatory_event", "aligned_faction")


@router.get("/cards/export")
def export_cards(game_type: str, format: str = "csv", db: Session = Depends(get_db),
                 _: his_models.User = Depends(get_castle_user)):
    """The card catalogue of a game type as it is loaded, read-only: CSV in the import's own
    columns (it imports back as it is), or JSON with ?format=json. Public from 1 December
    2026; signed-in users only since 21 December 2026 (the owner's decision: it carries the
    full card texts, which the public repository leaves out). In a browser the session
    cookie is enough, so a plain download link still works."""
    from fastapi.responses import Response
    cards = (db.query(castle_models.CastleCard)
             .filter(castle_models.CastleCard.game_type_code == game_type)
             .order_by(castle_models.CastleCard.card_natural_id).all())
    rows = []
    for c in cards:
        rows.append({
            "card_natural_id": c.card_natural_id, "name": c.name, "description": c.description or "",
            "type": c.card_type or "", "deck_type": c.deck_type, "ops_value": c.ops_value,
            "ops_value_headline": "" if c.ops_value_headline is None else c.ops_value_headline,
            "is_home_card": "TRUE" if c.is_home_card else "FALSE", "home_card_faction": c.home_card_faction or "",
            "home_card_condition": c.home_card_condition or "", "available_from_turn": c.available_from_turn,
            "available_condition": c.available_condition or "", "after_event_action": c.after_event_action,
            "mandatory_event": "TRUE" if c.mandatory_event else "FALSE", "aligned_faction": c.aligned_faction or "",
        })
    if format == "json":
        return rows
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=EXPORT_COLUMNS)
    w.writeheader()
    w.writerows(rows)
    return Response(buf.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{game_type}-cards.csv"'})


@router.post("/admin/cards/import", response_model=CastleImportResult)
async def import_cards(
    game_type_code: str = Form(...),
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    if current_user.role != his_models.UserRole.admin:
        raise HTTPException(403, "Admin only")
    from .. import catalog_code
    content = await file.read()
    if catalog_code.coded(game_type_code):
        return _import_texts(db, game_type_code, content.decode("utf-8-sig"))

    text = content.decode("utf-8-sig")

    reader = csv.DictReader(io.StringIO(text))
    added, updated = 0, 0
    errors: List[str] = []

    for lineno, row in enumerate(reader, start=2):
        try:
            natural_id = row.get("card_natural_id", "").strip()
            if not natural_id:
                raise ValueError("card_natural_id is required")

            fields = row_fields(row)

            existing = db.query(castle_models.CastleCard).filter(
                castle_models.CastleCard.game_type_code == game_type_code,
                castle_models.CastleCard.card_natural_id == natural_id,
            ).first()

            if existing:
                for k, v in fields.items():
                    setattr(existing, k, v)
                updated += 1
            else:
                db.add(castle_models.CastleCard(
                    game_type_code=game_type_code,
                    card_natural_id=natural_id,
                    **fields,
                ))
                added += 1

        except Exception as exc:
            errors.append(f"Row {lineno}: {exc}")

    if errors and added == 0 and updated == 0:
        raise HTTPException(422, detail="\n".join(errors))

    db.commit()
    commands.invalidate_catalog_cache()   # the catalog is an input of the rules
    return {"added": added, "updated": updated, "errors": errors}


def _import_texts(db: Session, game_type_code: str, text: str) -> dict:
    """TM and IE (castle/catalog_code.py): their cards are defined in the code, all but the
    text, which stays out of the public repository. The CSV changes only the text of cards
    the code knows; its other columns are not read."""
    updated, errors = 0, []
    have = {c.card_natural_id: c for c in db.query(castle_models.CastleCard)
            .filter(castle_models.CastleCard.game_type_code == game_type_code)}
    for lineno, row in enumerate(csv.DictReader(io.StringIO(text)), start=2):
        nid = (row.get("card_natural_id") or "").strip()
        if "description" not in row:
            errors.append(f"Row {lineno}: no description column (only the text is imported for {game_type_code.upper()})")
            continue
        card = have.get(nid)
        if card is None:
            errors.append(f"Row {lineno}: {nid or 'no card_natural_id'} is not a {game_type_code.upper()} card of the code")
            continue
        new = _opt_multiline(row.get("description", ""))
        if card.description != new:
            card.description = new
            updated += 1
    if errors and not updated:
        raise HTTPException(422, detail="\n".join(errors))
    db.commit()
    return {"added": 0, "updated": updated, "errors": errors}


_STATE_WORDS = {"in_deck": "in a deck", "in_hand": "in a hand", "discarded": "discarded",
                "removed": "removed from play", "in_play": "in play"}


@router.delete("/admin/cards/{game_type_code}/{natural_id}")
def delete_card(
    game_type_code: str,
    natural_id: str,
    force: bool = False,
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """Delete a single card from the catalogue (admin). Refused while the card
    has copies in games (in a deck, a hand, the discard pile…) unless `force`:
    then those copies are taken out of every game first, with a journal note."""
    if current_user.role != his_models.UserRole.admin:
        raise HTTPException(403, "Admin only")
    from .. import catalog_code
    if catalog_code.coded(game_type_code):
        raise HTTPException(400, f"The {game_type_code.upper()} cards are defined in the code: they are not deleted here")

    card = db.query(castle_models.CastleCard).filter(
        castle_models.CastleCard.game_type_code == game_type_code,
        castle_models.CastleCard.card_natural_id == natural_id.strip(),
    ).first()
    if not card:
        raise HTTPException(404, "Card not found")

    insts = db.query(castle_models.CastleGameCardInstance).filter(
        castle_models.CastleGameCardInstance.card_id == card.id
    ).all()
    if insts and not force:
        where = {}
        for i in insts:
            where[i.state] = where.get(i.state, 0) + 1
        games = len({i.game_id for i in insts})
        raise HTTPException(
            409,
            f"'{card.card_natural_id}' has {len(insts)} copy(ies) in {games} game(s) "
            f"({', '.join(f'{n} {_STATE_WORDS.get(st, st)}' for st, n in sorted(where.items()))}). "
            "Delete anyway to take it out of those games too.",
        )

    if insts:
        from ..deck_engine import _log
        ids = [i.id for i in insts]
        M = castle_models
        db.query(M.CastleShownCard).filter(M.CastleShownCard.card_instance_id.in_(ids)).delete(synchronize_session=False)
        db.query(M.CastleEdictSubmission).filter(M.CastleEdictSubmission.card_instance_id.in_(ids)).delete(synchronize_session=False)
        db.query(M.CastleHeadlinesSubmission).filter(
            (M.CastleHeadlinesSubmission.headline_card_instance_id.in_(ids))
            | (M.CastleHeadlinesSubmission.support_card_instance_id.in_(ids))
        ).delete(synchronize_session=False)
        for gid in sorted({i.game_id for i in insts}):
            game = db.get(M.CastleGame, gid)
            held = [i for i in insts if i.game_id == gid and i.state == "in_hand"]
            _log(db, gid, (game.current_turn if game else 1) or 1, current_user.id, current_user.display_name, "message", {
                "text": f"🗑 Card {card.card_natural_id} '{card.name}' was deleted from the {game_type_code.upper()} "
                        f"catalogue by an administrator and taken out of this game"
                        + (" (it was in a hand)" if held else "") + ".",
                "faction": "moderator",
            })
        for i in insts:
            db.delete(i)
        db.flush()

    name = card.name
    db.delete(card)
    db.commit()
    commands.invalidate_catalog_cache()   # the catalog is an input of the rules
    return {"deleted": card.card_natural_id, "name": name, "removed_from_games": len(insts)}


"""The card catalogues kept in the code (the owner's decision, 21 Dec 2026): Tanto Monta
and Imperial Elegy. A change to one of their cards is a change to its rules, made in
the code anyway, so the card is defined there too: games/<code>/catalog.json, one row
per card in the columns of the Card Manifest CSV, all but the text. The server writes
them into castle_cards when it starts (sync), so the Card Manifest still lists them.

The card texts stay out of this public repository: they live in the database, and the
Card Manifest's CSV import changes only them for these game types (its other columns
are read from here). The delete refuses these game types.

A card is matched by its natural id and updated in place (the games keep their copies).
A card in the database that the file lacks is left alone and reported."""
import json
import logging
import os
from typing import Dict, List, Tuple

from sqlalchemy.orm import Session

from . import models

logger = logging.getLogger(__name__)

_DIR = os.path.join(os.path.dirname(__file__), "games")
CODED: Dict[str, str] = {
    "tm": os.path.join(_DIR, "tm", "catalog.json"),
    "ie": os.path.join(_DIR, "ie", "catalog.json"),
}


def coded(game_type: str) -> bool:
    return (game_type or "").lower() in CODED


def rows(game_type: str) -> List[dict]:
    """The catalogue's rows, as the CSV import reads them (strings; TRUE/FALSE)."""
    with open(CODED[game_type], encoding="utf-8") as f:
        data = json.load(f)
    out = []
    for r in data:
        out.append({k: ("" if v is None else ("TRUE" if v else "FALSE") if isinstance(v, bool) else str(v))
                    for k, v in r.items()})
    return out


def sync(db: Session, game_type: str) -> Tuple[int, int, List[str]]:
    """Writes the code's catalogue into castle_cards (no commit). Returns (added,
    updated, ids in the database the file lacks)."""
    from .routers.cards import row_fields
    have = {c.card_natural_id: c for c in
            db.query(models.CastleCard).filter(models.CastleCard.game_type_code == game_type)}
    added = updated = 0
    seen = set()
    for r in rows(game_type):
        nid = r["card_natural_id"].strip()
        seen.add(nid)
        fields = row_fields(r)
        fields.pop("description", None)            # the text is the database's (see above)
        card = have.get(nid)
        if card is None:
            db.add(models.CastleCard(game_type_code=game_type, card_natural_id=nid, **fields))
            added += 1
            continue
        if any(getattr(card, k) != v for k, v in fields.items()):
            for k, v in fields.items():
                setattr(card, k, v)
            updated += 1
    return added, updated, sorted(set(have) - seen)


def sync_all(db: Session) -> Dict[str, Tuple[int, int, List[str]]]:
    out = {g: sync(db, g) for g in CODED}
    db.commit()
    if any(a or u for a, u, _ in out.values()):
        from . import commands
        commands.invalidate_catalog_cache()     # the catalogue is an input of the rules
    return out

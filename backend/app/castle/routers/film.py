"""Watching a finished game again (castle/film.py): every play, every hand face up."""
import gzip

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from sqlalchemy.orm import Session

from ... import models as his_models
from ...database import get_db
from .. import film
from ..auth import get_castle_user
from .games import _get_game_or_404

router = APIRouter(prefix="/api/castle", tags=["castle-replay"])


@router.get("/games/{game_id}/replay")
def game_replay(game_id: int, request: Request, db: Session = Depends(get_db),
                current_user: his_models.User = Depends(get_castle_user)):
    """The whole game, play by play, for whoever may open it, once it is over. While it is
    played, or its end waits for the moderator, nobody gets it: it shows every hand."""
    game = _get_game_or_404(db, game_id)
    try:
        body = film.body(db, game)
    except film.Refused as e:
        raise HTTPException(409, str(e))
    head = {"Cache-Control": "private, no-store", "Vary": "Accept-Encoding"}
    if "gzip" in (request.headers.get("accept-encoding") or ""):
        head["Content-Encoding"] = "gzip"          # already compressed: the middleware leaves it alone
    else:
        body = gzip.decompress(body)
    return Response(body, media_type="application/json", headers=head)

from fastapi import APIRouter
import json
import os

router = APIRouter(prefix="/api/cities", tags=["cities"])

_DATA_FILE = os.path.join(os.path.dirname(__file__), "..", "data", "cities.json")
_CACHE: list | None = None


@router.get("/")
def get_cities():
    """Return the world cities catalogue. Loaded once from data/cities.json."""
    global _CACHE
    if _CACHE is None:
        if not os.path.isfile(_DATA_FILE):
            return []
        with open(_DATA_FILE, encoding="utf-8") as f:
            _CACHE = json.load(f)
    return _CACHE

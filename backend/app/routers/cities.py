from fastapi import APIRouter
import csv
import json
import os

router = APIRouter(prefix="/api/cities", tags=["cities"])

_DATA_DIR = os.path.join(os.path.dirname(__file__), "..", "data")
_CACHE: list | None = None


def _load_from_csv(path: str) -> list:
    cities = []
    with open(path, encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        for i, row in enumerate(reader, 1):
            cities.append({
                "id":      int(row.get("id", i)),
                "name":    row.get("name", "").strip(),
                "region":  row.get("region", "").strip(),
                "country": row.get("country", "").strip(),
                "tz":      row.get("tz", "").strip(),
                "lat":     float(row.get("lat", 0) or 0),
                "lon":     float(row.get("lon", 0) or 0),
            })
    return cities


@router.get("/")
def get_cities():
    """Return the world cities catalogue. Prefers cities.csv, falls back to cities.json."""
    global _CACHE
    if _CACHE is None:
        csv_path  = os.path.join(_DATA_DIR, "cities.csv")
        json_path = os.path.join(_DATA_DIR, "cities.json")
        if os.path.isfile(csv_path):
            _CACHE = _load_from_csv(csv_path)
        elif os.path.isfile(json_path):
            with open(json_path, encoding="utf-8") as f:
                _CACHE = json.load(f)
        else:
            _CACHE = []
    return _CACHE

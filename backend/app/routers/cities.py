from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.orm import Session
from typing import Optional
from array import array
import csv
import hashlib
import heapq
import json
import math
import os
import re
import unicodedata
import urllib.request as _urllib

from ..database import get_db
from .. import models, auth as auth_utils

router = APIRouter(prefix="/api/cities", tags=["cities"])

# CSV / JSON live at backend/app/  (one level up from this routers/ directory)
_DATA_DIR = os.path.join(os.path.dirname(__file__), "..")

# The ~15.5k-row catalogue used to be cached as a list of dicts (~10 MB
# resident). It is immutable per process, so it is now kept in a compact form
# (~2.7 MB total) that also serves requests faster:
#   payload    – the full catalogue pre-serialized as JSON bytes, returned
#                as-is by GET / (no per-request re-serialization of 15k dicts)
#   offs/ends  – byte offsets of each row inside payload, so /nearest can
#                json.loads() just its n winning rows
#   lats/lons  – flat float arrays for the haversine scan
_CATALOGUE: "_Catalogue | None" = None


class _Catalogue:
    __slots__ = ("payload", "etag", "offs", "ends", "lats", "lons")

    def __init__(self, rows: list):
        # ensure_ascii=False + compact separators match exactly what FastAPI's
        # JSONResponse used to produce for this data, byte for byte.
        parts = [
            json.dumps(r, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            for r in rows
        ]
        self.payload = b"[" + b",".join(parts) + b"]"
        self.etag = '"' + hashlib.sha256(self.payload).hexdigest()[:32] + '"'
        self.offs = array("Q")
        self.ends = array("Q")
        pos = 1
        for p in parts:
            self.offs.append(pos)
            pos += len(p)
            self.ends.append(pos)
            pos += 1  # the separating comma (or closing bracket)
        self.lats = array("d", (r.get("lat") or 0.0 for r in rows))
        self.lons = array("d", (r.get("lon") or 0.0 for r in rows))

    def row(self, i: int) -> dict:
        return json.loads(self.payload[self.offs[i]:self.ends[i]])

    def nearest(self, lat: float, lon: float, n: int) -> list[dict]:
        lats, lons = self.lats, self.lons
        idx = heapq.nsmallest(
            n, range(len(lats)),
            key=lambda i: _haversine_km(lat, lon, lats[i], lons[i]),
        )
        return [self.row(i) for i in idx]

# ---------------------------------------------------------------------------
# IANA lookup table
# Maps the city-name prefix used in display tz strings (e.g. "Los_Angeles"
# from "Los_Angeles: UTC-8(-7)") to an IANA timezone identifier.
# ---------------------------------------------------------------------------
_TZ_NAME_TO_IANA: dict[str, str] = {
    # UTC / GMT
    "UTC": "UTC", "GMT": "UTC",
    # Africa
    "Abidjan": "Africa/Abidjan", "Accra": "Africa/Accra",
    "Addis_Ababa": "Africa/Addis_Ababa", "Algiers": "Africa/Algiers",
    "Asmara": "Africa/Asmara", "Bamako": "Africa/Bamako",
    "Bangui": "Africa/Bangui", "Banjul": "Africa/Banjul",
    "Bissau": "Africa/Bissau", "Blantyre": "Africa/Blantyre",
    "Brazzaville": "Africa/Brazzaville", "Bujumbura": "Africa/Bujumbura",
    "Cairo": "Africa/Cairo", "Casablanca": "Africa/Casablanca",
    "Ceuta": "Africa/Ceuta", "Conakry": "Africa/Conakry",
    "Dakar": "Africa/Dakar", "Dar_es_Salaam": "Africa/Dar_es_Salaam",
    "Djibouti": "Africa/Djibouti", "Douala": "Africa/Douala",
    "El_Aaiun": "Africa/El_Aaiun", "Freetown": "Africa/Freetown",
    "Gaborone": "Africa/Gaborone", "Harare": "Africa/Harare",
    "Johannesburg": "Africa/Johannesburg", "Juba": "Africa/Juba",
    "Kampala": "Africa/Kampala", "Khartoum": "Africa/Khartoum",
    "Kigali": "Africa/Kigali", "Kinshasa": "Africa/Kinshasa",
    "Lagos": "Africa/Lagos", "Libreville": "Africa/Libreville",
    "Lome": "Africa/Lome", "Luanda": "Africa/Luanda",
    "Lubumbashi": "Africa/Lubumbashi", "Lusaka": "Africa/Lusaka",
    "Malabo": "Africa/Malabo", "Maputo": "Africa/Maputo",
    "Maseru": "Africa/Maseru", "Mbabane": "Africa/Mbabane",
    "Mogadishu": "Africa/Mogadishu", "Monrovia": "Africa/Monrovia",
    "Nairobi": "Africa/Nairobi", "Ndjamena": "Africa/Ndjamena",
    "Niamey": "Africa/Niamey", "Nouakchott": "Africa/Nouakchott",
    "Ouagadougou": "Africa/Ouagadougou", "Porto-Novo": "Africa/Porto-Novo",
    "Sao_Tome": "Africa/Sao_Tome", "Tripoli": "Africa/Tripoli",
    "Tunis": "Africa/Tunis", "Windhoek": "Africa/Windhoek",
    # America – North
    "Adak": "America/Adak", "Anchorage": "America/Anchorage",
    "Boise": "America/Boise", "Cambridge_Bay": "America/Cambridge_Bay",
    "Chicago": "America/Chicago", "Dallas": "America/Chicago",
    "Denver": "America/Denver", "Detroit": "America/Detroit",
    "Edmonton": "America/Edmonton", "Halifax": "America/Halifax",
    "Houston": "America/Chicago", "Indianapolis": "America/Indiana/Indianapolis",
    "Juneau": "America/Juneau", "Los_Angeles": "America/Los_Angeles",
    "Miami": "America/New_York", "Minneapolis": "America/Chicago",
    "Montreal": "America/Toronto", "New_York": "America/New_York",
    "Nome": "America/Nome", "Phoenix": "America/Phoenix",
    "San_Francisco": "America/Los_Angeles", "Seattle": "America/Los_Angeles",
    "St_Johns": "America/St_Johns", "Toronto": "America/Toronto",
    "Vancouver": "America/Vancouver", "Whitehorse": "America/Whitehorse",
    "Winnipeg": "America/Winnipeg", "Yellowknife": "America/Yellowknife",
    # America – Mexico & Central
    "Belize": "America/Belize", "Costa_Rica": "America/Costa_Rica",
    "El_Salvador": "America/El_Salvador",
    "Guatemala": "America/Guatemala", "Guatemala_City": "America/Guatemala",
    "Havana": "America/Havana", "Honduras": "America/Tegucigalpa",
    "Jamaica": "America/Jamaica", "Managua": "America/Managua",
    "Mexico_City": "America/Mexico_City", "Monterrey": "America/Monterrey",
    "Nassau": "America/Nassau", "Panama": "America/Panama",
    "Port-au-Prince": "America/Port-au-Prince", "Puerto_Rico": "America/Puerto_Rico",
    "San_Jose": "America/Costa_Rica", "Tegucigalpa": "America/Tegucigalpa",
    "Tijuana": "America/Tijuana",
    # America – Caribbean & Atlantic islands
    "Anguilla": "America/Anguilla", "Antigua": "America/Antigua",
    "Aruba": "America/Aruba", "Barbados": "America/Barbados",
    "Curacao": "America/Curacao", "Dominica": "America/Dominica",
    "Grenada": "America/Grenada", "Guadeloupe": "America/Guadeloupe",
    "Martinique": "America/Martinique", "Miquelon": "America/Miquelon",
    "Saint-Pierre": "America/Miquelon", "Montserrat": "America/Montserrat",
    "Nuuk": "America/Nuuk", "Port_of_Spain": "America/Port_of_Spain",
    "Santo_Domingo": "America/Santo_Domingo",
    "St_Kitts": "America/St_Kitts", "St_Lucia": "America/St_Lucia",
    "St_Vincent": "America/St_Vincent", "Tortola": "America/Tortola",
    # America – South
    "Asuncion": "America/Asuncion", "Bogota": "America/Bogota",
    "Buenos_Aires": "America/Argentina/Buenos_Aires", "Caracas": "America/Caracas",
    "Cayenne": "America/Cayenne", "Cordoba": "America/Argentina/Cordoba",
    "Guayaquil": "America/Guayaquil", "Guyana": "America/Guyana",
    "La_Paz": "America/La_Paz", "Lima": "America/Lima",
    "Maceio": "America/Maceio", "Manaus": "America/Manaus",
    "Mendoza": "America/Argentina/Mendoza", "Montevideo": "America/Montevideo",
    "Noronha": "America/Noronha", "Fernando_de_Noronha": "America/Noronha",
    "Paramaribo": "America/Paramaribo", "Recife": "America/Recife",
    "Rio_Branco": "America/Rio_Branco", "Santiago": "America/Santiago",
    "Sao_Paulo": "America/Sao_Paulo", "South_Georgia": "Atlantic/South_Georgia",
    # Atlantic
    "Azores": "Atlantic/Azores", "Bermuda": "Atlantic/Bermuda",
    "Canary": "Atlantic/Canary", "Cape_Verde": "Atlantic/Cape_Verde",
    "Faroe": "Atlantic/Faroe", "Madeira": "Atlantic/Madeira",
    "Pitcairn": "Pacific/Pitcairn", "Praia": "Atlantic/Cape_Verde",
    "Ponta_Delgada": "Atlantic/Azores",
    "Reykjavik": "Atlantic/Reykjavik", "St_Helena": "Atlantic/St_Helena",
    "Stanley": "Atlantic/Stanley",
    # Asia
    "Aden": "Asia/Aden", "Almaty": "Asia/Almaty",
    "Amman": "Asia/Amman", "Anadyr": "Asia/Anadyr",
    "Aqtau": "Asia/Aqtau", "Aqtobe": "Asia/Aqtobe",
    "Ashgabat": "Asia/Ashgabat", "Atyrau": "Asia/Atyrau",
    "Baghdad": "Asia/Baghdad", "Bahrain": "Asia/Bahrain",
    "Baku": "Asia/Baku", "Bangkok": "Asia/Bangkok",
    "Barnaul": "Asia/Barnaul", "Beirut": "Asia/Beirut",
    "Bishkek": "Asia/Bishkek", "Brunei": "Asia/Brunei",
    "Chita": "Asia/Chita", "Choibalsan": "Asia/Choibalsan",
    "Colombo": "Asia/Colombo", "Damascus": "Asia/Damascus",
    "Dhaka": "Asia/Dhaka", "Dili": "Asia/Dili",
    "Dubai": "Asia/Dubai", "Dushanbe": "Asia/Dushanbe",
    "Famagusta": "Asia/Famagusta", "Gaza": "Asia/Gaza",
    "Hebron": "Asia/Hebron", "Ho_Chi_Minh": "Asia/Ho_Chi_Minh",
    "Hong_Kong": "Asia/Hong_Kong", "Hovd": "Asia/Hovd",
    "Irkutsk": "Asia/Irkutsk", "Istanbul": "Europe/Istanbul",
    "Jakarta": "Asia/Jakarta", "Jayapura": "Asia/Jayapura",
    "Jerusalem": "Asia/Jerusalem", "Kabul": "Asia/Kabul",
    "Kamchatka": "Asia/Kamchatka", "Kamtsjatka": "Asia/Kamchatka",
    "Karachi": "Asia/Karachi", "Kathmandu": "Asia/Kathmandu",
    "Khandyga": "Asia/Khandyga", "Kolkata": "Asia/Kolkata",
    "Krasnoyarsk": "Asia/Krasnoyarsk", "Kuala_Lumpur": "Asia/Kuala_Lumpur",
    "Kuching": "Asia/Kuching", "Kuwait": "Asia/Kuwait",
    "Macau": "Asia/Macau", "Magadan": "Asia/Magadan",
    "Makassar": "Asia/Makassar", "Manila": "Asia/Manila",
    "Muscat": "Asia/Muscat", "Mumbai": "Asia/Kolkata",
    "New_Delhi": "Asia/Kolkata", "Delhi": "Asia/Kolkata",
    "Nicosia": "Asia/Nicosia", "Novokuznetsk": "Asia/Novokuznetsk",
    "Novosibirsk": "Asia/Novosibirsk", "Omsk": "Asia/Omsk",
    "Oral": "Asia/Oral", "Phnom_Penh": "Asia/Phnom_Penh",
    "Pontianak": "Asia/Pontianak", "Pyongyang": "Asia/Pyongyang",
    "Qatar": "Asia/Qatar", "Qostanay": "Asia/Qostanay",
    "Qyzylorda": "Asia/Qyzylorda", "Riyadh": "Asia/Riyadh",
    "Sakhalin": "Asia/Sakhalin", "Samarkand": "Asia/Samarkand",
    "Seoul": "Asia/Seoul", "Shanghai": "Asia/Shanghai",
    "Beijing": "Asia/Shanghai", "Singapore": "Asia/Singapore",
    "Srednekolymsk": "Asia/Srednekolymsk", "Taipei": "Asia/Taipei",
    "Tashkent": "Asia/Tashkent", "Tbilisi": "Asia/Tbilisi",
    "Tehran": "Asia/Tehran", "Tel_Aviv": "Asia/Jerusalem",
    "Thimphu": "Asia/Thimphu", "Tokyo": "Asia/Tokyo",
    "Tomsk": "Asia/Tomsk", "Ulaanbaatar": "Asia/Ulaanbaatar",
    "Urumqi": "Asia/Urumqi", "Ust-Nera": "Asia/Ust-Nera",
    "Vientiane": "Asia/Vientiane", "Vladivostok": "Asia/Vladivostok",
    "Yakutsk": "Asia/Yakutsk", "Yangon": "Asia/Yangon",
    "Yekaterinburg": "Asia/Yekaterinburg", "Yerevan": "Asia/Yerevan",
    # Australia
    "Adelaide": "Australia/Adelaide", "Brisbane": "Australia/Brisbane",
    "Broken_Hill": "Australia/Broken_Hill", "Canberra": "Australia/Sydney",
    "Darwin": "Australia/Darwin", "Eucla": "Australia/Eucla",
    "Hobart": "Australia/Hobart", "Lindeman": "Australia/Lindeman",
    "Lord_Howe": "Australia/Lord_Howe", "Melbourne": "Australia/Melbourne",
    "Perth": "Australia/Perth", "Sydney": "Australia/Sydney",
    # Europe
    "Amsterdam": "Europe/Amsterdam", "Andorra": "Europe/Andorra",
    "Astrakhan": "Europe/Astrakhan", "Athens": "Europe/Athens",
    "Barcelona": "Europe/Madrid", "Belgrade": "Europe/Belgrade",
    "Berlin": "Europe/Berlin", "Bratislava": "Europe/Bratislava",
    "Brussels": "Europe/Brussels", "Bucharest": "Europe/Bucharest",
    "Budapest": "Europe/Budapest", "Busingen": "Europe/Busingen",
    "Chisinau": "Europe/Chisinau", "Copenhagen": "Europe/Copenhagen",
    "Dublin": "Europe/Dublin", "Frankfurt": "Europe/Berlin",
    "Geneva": "Europe/Zurich", "Guernsey": "Europe/Guernsey",
    "Helsinki": "Europe/Helsinki", "Isle_of_Man": "Europe/Isle_of_Man",
    "Jersey": "Europe/Jersey", "Kaliningrad": "Europe/Kaliningrad",
    "Kiev": "Europe/Kyiv", "Kirov": "Europe/Kirov",
    "Kyiv": "Europe/Kyiv", "Lisbon": "Europe/Lisbon",
    "Ljubljana": "Europe/Ljubljana", "London": "Europe/London",
    "Luxembourg": "Europe/Luxembourg", "Madrid": "Europe/Madrid",
    "Malta": "Europe/Malta", "Mariehamn": "Europe/Mariehamn",
    "Minsk": "Europe/Minsk", "Monaco": "Europe/Monaco",
    "Moscow": "Europe/Moscow", "Munich": "Europe/Berlin",
    "Oslo": "Europe/Oslo", "Paris": "Europe/Paris",
    "Podgorica": "Europe/Podgorica", "Prague": "Europe/Prague",
    "Riga": "Europe/Riga", "Rome": "Europe/Rome",
    "Samara": "Europe/Samara", "San_Marino": "Europe/San_Marino",
    "Sarajevo": "Europe/Sarajevo", "Saratov": "Europe/Saratov",
    "Simferopol": "Europe/Simferopol", "Skopje": "Europe/Skopje",
    "Sofia": "Europe/Sofia", "Stockholm": "Europe/Stockholm",
    "Tallinn": "Europe/Tallinn", "Tirana": "Europe/Tirane",
    "Ulyanovsk": "Europe/Ulyanovsk", "Vaduz": "Europe/Vaduz",
    "Vatican": "Europe/Vatican", "Vienna": "Europe/Vienna",
    "Vilnius": "Europe/Vilnius", "Volgograd": "Europe/Volgograd",
    "Warsaw": "Europe/Warsaw", "Zagreb": "Europe/Zagreb",
    "Zurich": "Europe/Zurich",
    # Indian Ocean
    "Antananarivo": "Indian/Antananarivo", "Chagos": "Indian/Chagos",
    "Christmas": "Indian/Christmas", "Cocos": "Indian/Cocos",
    "Comoro": "Indian/Comoro", "Kerguelen": "Indian/Kerguelen",
    "Mahe": "Indian/Mahe", "Maldives": "Indian/Maldives",
    "Mauritius": "Indian/Mauritius", "Mayotte": "Indian/Mayotte",
    "Reunion": "Indian/Reunion",
    # Pacific
    "Apia": "Pacific/Apia", "Auckland": "Pacific/Auckland",
    "Bougainville": "Pacific/Bougainville",
    "Chatham": "Pacific/Chatham", "Chatham_Islands": "Pacific/Chatham",
    "Chuuk": "Pacific/Chuuk", "Easter": "Pacific/Easter",
    "Efate": "Pacific/Efate", "Enderbury": "Pacific/Enderbury",
    "Fakaofo": "Pacific/Fakaofo", "Fiji": "Pacific/Fiji",
    "Funafuti": "Pacific/Funafuti", "Galapagos": "Pacific/Galapagos",
    "Gambier": "Pacific/Gambier", "Guadalcanal": "Pacific/Guadalcanal",
    "Guam": "Pacific/Guam", "Honolulu": "Pacific/Honolulu",
    "Howland_Island": "Pacific/Howland", "Kanton": "Pacific/Kanton",
    "Kiritimati": "Pacific/Kiritimati",
    "Christmas_Island,_Kiribati": "Pacific/Kiritimati",
    "Kosrae": "Pacific/Kosrae", "Kwajalein": "Pacific/Kwajalein",
    "Majuro": "Pacific/Majuro", "Marquesas": "Pacific/Marquesas",
    "Marquesas_Islands": "Pacific/Marquesas",
    "Midway": "Pacific/Midway", "Nauru": "Pacific/Nauru",
    "Niue": "Pacific/Niue", "Norfolk": "Pacific/Norfolk",
    "Noumea": "Pacific/Noumea", "Pago_Pago": "Pacific/Pago_Pago",
    "Palau": "Pacific/Palau", "Pitcairn": "Pacific/Pitcairn",
    "Pohnpei": "Pacific/Pohnpei", "Port_Moresby": "Pacific/Port_Moresby",
    "Rarotonga": "Pacific/Rarotonga", "Rikitea": "Pacific/Gambier",
    "Saipan": "Pacific/Saipan", "Tahiti": "Pacific/Tahiti",
    "Tarawa": "Pacific/Tarawa", "Tongatapu": "Pacific/Tongatapu",
    "Wake": "Pacific/Wake", "Wallis": "Pacific/Wallis",
}

_TZ_PREFIX_RE = re.compile(r"^([^:]+):")


def _strip_accents(s: str) -> str:
    return "".join(
        c for c in unicodedata.normalize("NFD", s)
        if unicodedata.category(c) != "Mn"
    )


def _resolve_iana(tz_display: str) -> str | None:
    """Map a display tz string like 'Los_Angeles: UTC-8(-7)' to an IANA timezone.

    Tries in order:
      1. Exact prefix
      2. Accent-stripped prefix        (São_Paulo → Sao_Paulo)
      3. Truncated at first ( or ,     (Fernando_de_Noronha_(…) → Fernando_de_Noronha)
      4. Truncated + accent-stripped
    """
    if not tz_display:
        return None
    m = _TZ_PREFIX_RE.match(tz_display.strip())
    key = m.group(1).strip() if m else tz_display.strip()

    if key in _TZ_NAME_TO_IANA:
        return _TZ_NAME_TO_IANA[key]
    stripped = _strip_accents(key)
    if stripped in _TZ_NAME_TO_IANA:
        return _TZ_NAME_TO_IANA[stripped]
    short = re.split(r"[,(]", key)[0].strip()
    if short != key:
        if short in _TZ_NAME_TO_IANA:
            return _TZ_NAME_TO_IANA[short]
        short_stripped = _strip_accents(short)
        if short_stripped in _TZ_NAME_TO_IANA:
            return _TZ_NAME_TO_IANA[short_stripped]
    return None


# ---------------------------------------------------------------------------
# City catalogue loading
# ---------------------------------------------------------------------------

def _safe_float(val, default=0.0):
    try:
        return float(val) if val not in (None, "", "N/A") else default
    except (ValueError, TypeError):
        return default


def _load_from_csv(path: str) -> list:
    cities = []
    with open(path, encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        for i, row in enumerate(reader, 1):
            # Support both "ID" (uppercase) and "id" (lowercase) header
            raw_id = row.get("id") or row.get("ID") or i
            tz_display = row.get("tz", "").strip()
            cities.append({
                "id":      int(raw_id) if str(raw_id).isdigit() else i,
                "name":    row.get("name", "").strip(),
                "region":  row.get("region", "").strip(),
                "country": row.get("country", "").strip(),
                "tz":      tz_display,
                "tz_iana": _resolve_iana(tz_display),
                "lat":     _safe_float(row.get("lat")),
                "lon":     _safe_float(row.get("lon")),
            })
    return cities


def _load_from_json(path: str) -> list:
    with open(path, encoding="utf-8") as f:
        cities = json.load(f)
    for c in cities:
        if "tz_iana" not in c:
            c["tz_iana"] = _resolve_iana(c.get("tz", ""))
    return cities


def _get_catalogue() -> _Catalogue:
    global _CATALOGUE
    if _CATALOGUE is None:
        csv_path  = os.path.join(_DATA_DIR, "cities.csv")
        json_path = os.path.join(_DATA_DIR, "cities.json")
        if os.path.isfile(csv_path):
            rows = _load_from_csv(csv_path)
        elif os.path.isfile(json_path):
            rows = _load_from_json(json_path)
        else:
            rows = []
        # The dict list is only needed to build the compact form; it is
        # dropped as soon as this function returns.
        _CATALOGUE = _Catalogue(rows)
    return _CATALOGUE


# ---------------------------------------------------------------------------
# Geolocation helpers
# ---------------------------------------------------------------------------

def _geolocate_ip(ip: str) -> tuple[float, float] | None:
    """Return (lat, lon) for an IP.  Tries ipapi.co (HTTPS) first, then ipinfo.io as fallback."""
    if not ip or ip in ("127.0.0.1", "::1", "localhost") or ip.startswith("192.168.") or ip.startswith("10."):
        return None

    # Primary: ipapi.co — HTTPS, free, 1k req/day
    try:
        url = f"https://ipapi.co/{ip}/json/"
        with _urllib.urlopen(url, timeout=5) as resp:
            data = json.loads(resp.read())
        lat = data.get("latitude")
        lon = data.get("longitude")
        if lat is not None and lon is not None and not data.get("error"):
            return float(lat), float(lon)
    except Exception:
        pass

    # Fallback: ipinfo.io — HTTPS, free, 50k req/month; loc is "lat,lon"
    try:
        url = f"https://ipinfo.io/{ip}/json"
        with _urllib.urlopen(url, timeout=5) as resp:
            data = json.loads(resp.read())
        loc = data.get("loc", "")
        if "," in loc:
            lat_s, lon_s = loc.split(",", 1)
            return float(lat_s), float(lon_s)
    except Exception:
        pass

    return None


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    R = 6371.0
    φ1, φ2 = math.radians(lat1), math.radians(lat2)
    Δφ = math.radians(lat2 - lat1)
    Δλ = math.radians(lon2 - lon1)
    a = math.sin(Δφ / 2) ** 2 + math.cos(φ1) * math.cos(φ2) * math.sin(Δλ / 2) ** 2
    return R * 2 * math.asin(math.sqrt(a))


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@router.get("/")
def get_cities(request: Request):
    """Return the full world cities catalogue.

    Serves pre-serialized JSON bytes (the catalogue is immutable per deploy)
    with an ETag + a short public max-age, so repeat page loads within the
    hour cost the server nothing and revalidations are 304s.
    """
    cat = _get_catalogue()
    headers = {
        "ETag": cat.etag,
        "Cache-Control": "public, max-age=3600",
    }
    if request.headers.get("if-none-match") == cat.etag:
        return Response(status_code=304, headers=headers)
    return Response(content=cat.payload, media_type="application/json", headers=headers)


@router.get("/nearest")
def cities_nearest_public(
    request: Request,
    n: int = 5,
    lat: Optional[float] = None,
    lon: Optional[float] = None,
):
    """Public endpoint — nearest cities by IP or explicit coords. No auth required."""
    if lat is None or lon is None:
        forwarded = request.headers.get("X-Forwarded-For", "")
        ip = forwarded.split(",")[0].strip() if forwarded else (
            request.client.host if request.client else ""
        )
        geo = _geolocate_ip(ip)
        if not geo:
            return {"lat": None, "lon": None, "nearest": []}
        lat, lon = geo

    nearest = _get_catalogue().nearest(lat, lon, n)
    return {"lat": lat, "lon": lon, "nearest": nearest}


@router.get("/near-me")
def cities_near_me(
    request: Request,
    n: int = 5,
    lat: Optional[float] = None,
    lon: Optional[float] = None,
    current_user: models.User = Depends(auth_utils.get_current_user),
):
    """Return the N cities closest to the given coordinates (or caller's IP if no coords given).

    Also returns the user's currently saved city so the frontend can decide
    whether to include a 'keep current' option.
    """
    if lat is None or lon is None:
        forwarded = request.headers.get("X-Forwarded-For", "")
        ip = forwarded.split(",")[0].strip() if forwarded else (
            request.client.host if request.client else ""
        )
        geo = _geolocate_ip(ip)
        if not geo:
            return {
                "lat": None, "lon": None,
                "nearest": [], "current_city": current_user.city,
            }
        lat, lon = geo

    nearest = _get_catalogue().nearest(lat, lon, n)

    return {
        "lat": lat, "lon": lon,
        "nearest": nearest,
        "current_city": current_user.city,
    }

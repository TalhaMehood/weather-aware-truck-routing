"""Place search for the origin and destination boxes.

Live provider: Photon (https://photon.komoot.io), an OpenStreetMap geocoder that
needs no key. Results are biased towards the centre of the contiguous US because
the tool plans US truck trips. Typing "lat, lon" skips the geocoder entirely.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import asdict, dataclass

from django.conf import settings
from django.core.cache import cache

from .http import get_json

PHOTON_URL = "https://photon.komoot.io/api/"
US_CENTRE = (39.5, -98.35)
COORD_RE = re.compile(r"^\s*(-?\d{1,2}(?:\.\d+)?)\s*,\s*(-?\d{1,3}(?:\.\d+)?)\s*$")


@dataclass(frozen=True)
class Place:
    label: str
    lat: float
    lon: float

    def as_dict(self) -> dict:
        return asdict(self)


# Offline gazetteer, used only when GEOCODER=demo (tests, no network).
DEMO_PLACES = [
    Place("Dallas, Texas, USA", 32.7767, -96.7970),
    Place("Denver, Colorado, USA", 39.7392, -104.9903),
    Place("Houston, Texas, USA", 29.7604, -95.3698),
    Place("Oklahoma City, Oklahoma, USA", 35.4676, -97.5164),
    Place("Amarillo, Texas, USA", 35.2220, -101.8313),
    Place("Kansas City, Missouri, USA", 39.0997, -94.5786),
    Place("Albuquerque, New Mexico, USA", 35.0844, -106.6504),
    Place("Chicago, Illinois, USA", 41.8781, -87.6298),
    Place("Atlanta, Georgia, USA", 33.7490, -84.3880),
    Place("Los Angeles, California, USA", 34.0522, -118.2437),
    Place("Phoenix, Arizona, USA", 33.4484, -112.0740),
    Place("Salt Lake City, Utah, USA", 40.7608, -111.8910),
]


def parse_coordinates(text: str) -> Place | None:
    m = COORD_RE.match(text)
    if not m:
        return None
    lat, lon = float(m.group(1)), float(m.group(2))
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return None
    return Place(f"{lat:.4f}, {lon:.4f}", lat, lon)


def search(query: str, limit: int = 6) -> list[Place]:
    text = (query or "").strip()
    if len(text) < 2:
        return []
    direct = parse_coordinates(text)
    if direct:
        return [direct]

    if settings.GEOCODER == "demo":
        needle = text.lower()
        return [p for p in DEMO_PLACES if needle in p.label.lower()][:limit]

    key = "geocode:" + hashlib.sha1(f"{text.lower()}|{limit}".encode()).hexdigest()
    cached = cache.get(key)
    if cached is not None:
        return cached

    data = get_json(
        "Photon geocoder",
        PHOTON_URL,
        {"q": text, "limit": limit, "lang": "en", "lat": US_CENTRE[0], "lon": US_CENTRE[1]},
        timeout=8,
    )
    places: list[Place] = []
    seen: set[str] = set()
    for feature in data.get("features", []):
        place = _feature_to_place(feature)
        if place and place.label not in seen:
            seen.add(place.label)
            places.append(place)
    cache.set(key, places, 60 * 60 * 24)
    return places


def _feature_to_place(feature: dict) -> Place | None:
    try:
        lon, lat = feature["geometry"]["coordinates"][:2]
    except (KeyError, TypeError, ValueError):
        return None
    props = feature.get("properties", {})
    street = " ".join(x for x in (props.get("housenumber"), props.get("street")) if x)
    name = props.get("name") or street
    parts: list[str] = []
    for part in (name, props.get("city"), props.get("state")):
        if part and part not in parts:
            parts.append(part)
    country = props.get("country")
    if country:
        parts.append("USA" if props.get("countrycode") == "US" else country)
    if not parts:
        return None
    return Place(", ".join(parts), float(lat), float(lon))

"""Three route options between two places.

Live provider: OSRM (https://project-osrm.org), car profile, no key needed.

OSRM often returns fewer than three alternatives for long trips (Dallas to
Denver gives two). When that happens a third, genuinely different route is
built by routing through a via point pushed sideways from the middle of the
fastest route, and it is kept only if it does not mostly overlap the others
and is not an absurd detour.

ETAs: OSRM's car profile assumes car speeds (75 to 80 mph on rural interstates).
Every road segment is slowed to at most TRUCK_MAX_SPEED_MPH so the truck's
arrival times, and therefore the forecast hour used at each checkpoint, are
realistic. Driver breaks are not modelled.
"""

from __future__ import annotations

import json
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from django.conf import settings
from django.core.cache import cache

from . import geo
from .geo import LatLon
from .http import UpstreamError, get_json

FIXTURE = Path(__file__).resolve().parent.parent / "fixtures" / "osrm_dallas_denver.json"
MAX_DETOUR = 1.6  # a via route may take at most 60% longer than the fastest
MAX_OVERLAP = 0.75  # and must share at most 75% of its length with any other route
VIA_OFFSETS = (0.18, -0.18, 0.3, -0.3)  # share of the straight-line trip length


_throttle_lock = threading.Lock()
_last_call = 0.0


def _throttle() -> None:
    """The public OSRM server asks for at most one request per second."""
    global _last_call
    with _throttle_lock:
        wait = _last_call + settings.OSRM_MIN_INTERVAL_S - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        _last_call = time.monotonic()


@dataclass
class Route:
    points: list[LatLon]
    seg_mi: list[float]
    seg_s: list[float]
    roads: str = ""
    source: str = "osrm"
    id: str = ""
    name: str = ""
    cum_mi: list[float] = field(init=False)
    cum_s: list[float] = field(init=False)

    def __post_init__(self) -> None:
        self.cum_mi = geo.cumulative(self.seg_mi)
        self.cum_s = geo.cumulative(self.seg_s)

    @property
    def distance_mi(self) -> float:
        return self.cum_mi[-1]

    @property
    def duration_s(self) -> float:
        return self.cum_s[-1]


def get_routes(origin: LatLon, destination: LatLon, wanted: int = 3) -> tuple[list[Route], list[str]]:
    """Up to `wanted` distinct routes, fastest first, plus notes for the user."""
    provider = settings.ROUTING_PROVIDER
    if provider == "fixture":
        routes = _fixture_routes(origin, destination)
        notes = ["Offline sample routes (recorded from OSRM for Dallas to Denver, simplified)."]
    else:
        routes, notes = _osrm_routes(origin, destination, wanted)

    routes.sort(key=lambda r: r.duration_s)
    for i, route in enumerate(routes):
        route.id = "ABC"[i] if i < 3 else str(i + 1)
        route.name = f"Route {route.id}"
    return routes, notes


# --------------------------------------------------------------------------- OSRM


def _osrm_url(points: list[LatLon]) -> str:
    coords = ";".join(f"{lon:.6f},{lat:.6f}" for lat, lon in points)
    return f"{settings.OSRM_BASE_URL.rstrip('/')}/route/v1/driving/{coords}"


def _osrm_request(points: list[LatLon], alternatives: int) -> list[dict]:
    key = "osrm:" + _osrm_url(points) + f"|{alternatives}"
    cached = cache.get(key)
    if cached is not None:
        return cached
    params = {
        "overview": "full",
        "geometries": "geojson",
        "annotations": "distance,duration",
        "steps": "true",  # OSRM only fills leg.summary (main road names) when steps are on
        "alternatives": str(alternatives) if alternatives else "false",
    }
    if len(points) > 2:
        params["continue_straight"] = "true"
    _throttle()
    data = get_json("OSRM router", _osrm_url(points), params, timeout=20)
    if data.get("code") != "Ok":
        if data.get("code") == "NoRoute":
            raise UpstreamError("OSRM router", "No drivable route exists between these places.")
        raise UpstreamError("OSRM router", f"OSRM could not route this trip ({data.get('code')}).")
    routes = data.get("routes", [])
    cache.set(key, routes, 60 * 60 * 6)
    return routes


def _osrm_routes(origin: LatLon, destination: LatLon, wanted: int) -> tuple[list[Route], list[str]]:
    notes: list[str] = []
    found: list[Route] = []
    for raw in _osrm_request([origin, destination], alternatives=wanted):
        route = parse_osrm_route(raw)
        if all(geo.overlap_fraction(route.points, r.points) < 0.95 for r in found):
            found.append(route)

    if not found:
        raise UpstreamError("OSRM router", "OSRM returned no routes.")
    found = found[:wanted]  # OSRM may return one more route than the number of alternatives asked for

    fastest = min(found, key=lambda r: r.duration_s)
    if len(found) < wanted:
        mid, _, _ = geo.interpolate_along(fastest.points, fastest.cum_mi, fastest.distance_mi / 2)
        for fraction in VIA_OFFSETS:
            if len(found) >= wanted:
                break
            via = geo.offset_point(origin, destination, mid, fraction)
            try:
                raw_routes = _osrm_request([origin, via, destination], alternatives=0)
            except UpstreamError:
                continue
            if not raw_routes:
                continue
            candidate = parse_osrm_route(raw_routes[0], source="via point")
            if candidate.duration_s > fastest.duration_s * MAX_DETOUR:
                continue
            if any(geo.overlap_fraction(candidate.points, r.points) > MAX_OVERLAP for r in found):
                continue
            found.append(candidate)

    if len(found) < wanted:
        notes.append(f"Only {len(found)} clearly different route(s) exist for this trip.")
    return found, notes


def parse_osrm_route(raw: dict, source: str = "osrm") -> Route:
    coords = raw["geometry"]["coordinates"]
    points: list[LatLon] = [(lat, lon) for lon, lat in coords]
    legs = raw.get("legs", [])
    dist_m: list[float] = []
    dur_s: list[float] = []
    for leg in legs:
        ann = leg.get("annotation") or {}
        dist_m.extend(ann.get("distance", []))
        dur_s.extend(ann.get("duration", []))

    if len(dist_m) != len(points) - 1 or len(dur_s) != len(points) - 1:
        # Annotations missing or misaligned: fall back to geometry distances
        # and the route's average speed.
        dist_m = [geo.haversine_mi(a, b) * geo.METERS_PER_MILE for a, b in zip(points, points[1:])]
        total = sum(dist_m) or 1.0
        dur_s = [d / total * float(raw["duration"]) for d in dist_m]

    seg_mi = [d / geo.METERS_PER_MILE for d in dist_m]
    seg_s = [truck_seconds(mi, s) for mi, s in zip(seg_mi, dur_s)]
    names: list[str] = []
    for leg in legs:
        for name in (leg.get("summary") or "").split(", "):
            if name and name not in names:
                names.append(name)
    roads = ", ".join(names)
    return Route(points=points, seg_mi=seg_mi, seg_s=seg_s, roads=roads, source=source)


def truck_seconds(miles: float, car_seconds: float) -> float:
    """Car travel time, slowed down to the truck speed cap where needed."""
    cap = settings.TRUCK_MAX_SPEED_MPH
    floor_s = miles / cap * 3600 if cap > 0 else 0.0
    return max(float(car_seconds), floor_s)


# ------------------------------------------------------------------------ fixture


def _fixture_routes(origin: LatLon, destination: LatLon) -> list[Route]:
    data = json.loads(FIXTURE.read_text())
    start = tuple(reversed(data["waypoints"][0]["location"]))
    end = tuple(reversed(data["waypoints"][-1]["location"]))
    if geo.haversine_mi(origin, start) > 40 or geo.haversine_mi(destination, end) > 40:
        raise UpstreamError(
            "Offline demo",
            "Offline demo mode only has the Dallas, TX to Denver, CO trip. "
            "Set ROUTING_PROVIDER=osrm to plan any trip.",
        )
    sources = ["osrm", "osrm", "via point"]
    return [parse_osrm_route(r, source=sources[min(i, 2)]) for i, r in enumerate(data["routes"])]

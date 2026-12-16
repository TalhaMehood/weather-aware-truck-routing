"""Turns a trip request into scored routes, a recommendation and a heatmap.

The steps, in order:

1. Get up to three routes (routing.py).
2. Put a checkpoint at the start, every `interval_mi` miles, and the destination,
   and work out the truck's ETA at each one from the route's own segment times,
   plus driver breaks and rests when hours of service are on (hos.py).
3. Read the forecast at each checkpoint for the time the truck is there, not the
   time it leaves, and classify it with the brief's rules (risk.py).
4. Each checkpoint stands for the road halfway to its neighbours, so a route's
   miles split cleanly into Low / Moderate / High / Severe / No Travel miles that
   add up to its length.
5. Rank routes by: fewest No Travel miles, fewest Severe miles, fewest High
   miles, lowest average risk, shortest travel time. The brief's order starts at
   Severe; No Travel goes in front because it is strictly worse than Severe.
6. Build a 0-48 h risk heatmap on a grid around all routes (plus the checkpoint
   locations, which are already fetched), starting at the departure time, using
   the same rules and load.

Forecast calls: Open-Meteo's free tier allows 600 locations a minute. Nearby
checkpoints share a forecast (snapped to 0.05 deg, about the model grid), and on
very long trips the snapping coarsens until the plan stays under
MAX_WEATHER_POINTS. The forecast window starts on a 6 hour boundary so small
changes to the departure time reuse cached forecasts.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from django.conf import settings

from . import geo, hos, risk, routing
from .geocoding import Place
from .geo import LatLon
from .weather import Series, WeatherProvider, get_provider, round_point

HEATMAP_HOURS = 48
CORRIDOR_MI = 35.0  # heatmap reaches this far either side of every route
MAX_GRID_CELLS = 160
GRID_STEPS = (0.25, 0.3, 0.35, 0.4, 0.5, 0.6, 0.75, 1.0, 1.25, 1.5, 2.0)
DRAW_TOLERANCE_DEG = 0.0015  # about 150 m; plenty for drawing at any zoom we use
MAX_WEATHER_POINTS = 450  # stays under Open-Meteo's 600 locations per minute
SNAP_STEPS = (0.05, 0.1, 0.15, 0.2, 0.3)

RANK_RULE = "Fewest No Travel miles, then fewest Severe miles, then fewest High miles, then lowest average risk, then shortest travel time."


@dataclass(frozen=True)
class TripRequest:
    origin: Place
    destination: Place
    departure: datetime  # timezone aware
    load_lb: float
    interval_mi: int
    hos: bool = True


def plan_trip(req: TripRequest, weather: WeatherProvider | None = None) -> dict:
    weather = weather or get_provider()
    routes, notes = routing.get_routes((req.origin.lat, req.origin.lon), (req.destination.lat, req.destination.lon))

    departure = req.departure.astimezone(timezone.utc)
    dep_ts = departure.timestamp()

    # Checkpoints: mile, position and wall-clock seconds after departure.
    checkpoints_per_route = [_checkpoints(route, req.interval_mi, req.hos) for route in routes]
    stops_per_route = [hos.stops(route.duration_s, req.hos) for route in routes]
    grid, cell_deg = corridor_grid(routes)

    # One weather call per distinct point: routes share their first and last miles.
    points, grid_slots, cp_slots, snap = _weather_points(grid, checkpoints_per_route)
    if snap > SNAP_STEPS[0]:
        notes.append(
            f"Long trip: checkpoint forecasts are read on a {snap:g} deg grid (about {snap * 69:.0f} mi) "
            "to stay within the free forecast API's limits."
        )

    longest = max(hos.wall_clock(r.duration_s, req.hos) for r in routes)
    start = departure.replace(hour=departure.hour - departure.hour % 6, minute=0, second=0, microsecond=0)
    needed = departure + timedelta(seconds=max(HEATMAP_HOURS * 3600, longest) + 3600)
    days = math.ceil((needed - start).total_seconds() / 86400)
    end = start + timedelta(days=days)
    series = weather.fetch(points, start, end)

    results = []
    used_slots: set[int] = set(grid_slots)
    for route, cps, slots, route_stops in zip(routes, checkpoints_per_route, cp_slots, stops_per_route):
        used_slots.update(slots)
        evaluated = [
            _evaluate(i, mile, pt, sec, series[s], dep_ts, req.load_lb)
            for i, ((mile, pt, sec), s) in enumerate(zip(cps, slots))
        ]
        stretches = _stretches(evaluated, route.distance_mi)
        results.append(
            {
                "id": route.id,
                "name": route.name,
                "roads": route.roads,
                "source": route.source,
                "metrics": _metrics(stretches, route, departure, req.hos),
                "geometry": _geometry(route, route_stops, req.hos),
                "checkpoints": evaluated,
                "stretches": stretches,
                "stops": [_stop_dict(route, st, departure) for st in route_stops],
            }
        )

    missing = sum(series[i].missing for i in used_slots)
    if missing:
        notes.append(f"The forecast had {missing} missing values; they were treated as calm weather.")

    heat_points = list(grid) + [(c["lat"], c["lon"]) for r in results for c in r["checkpoints"]]
    heat_slots = list(grid_slots) + [s for slots in cp_slots for s in slots]

    recommendation = recommend(results)
    for r in results:
        r["recommended"] = r["id"] == recommendation["route_id"]
        r["rank"] = recommendation["order"].index(r["id"]) + 1

    return {
        "request": {
            "origin": req.origin.as_dict(),
            "destination": req.destination.as_dict(),
            "departure": _iso(departure),
            "load_lb": req.load_lb,
            "interval_mi": req.interval_mi,
            "hos": req.hos,
        },
        "routes": results,
        "recommendation": recommendation,
        "heatmap": _heatmap(heat_points, heat_slots, series, dep_ts, req.load_lb, cell_deg, departure),
        "meta": {
            "weather_source": weather.name,
            "routing_source": "fixture" if settings.ROUTING_PROVIDER == "fixture" else "osrm",
            "truck_max_speed_mph": settings.TRUCK_MAX_SPEED_MPH,
            "weather_points": len(points),
            "hos": req.hos,
            "notes": notes,
            "generated_at": _iso(datetime.now(timezone.utc)),
        },
    }


# ------------------------------------------------------------------ checkpoints


def _checkpoints(route: routing.Route, interval_mi: int, with_hos: bool) -> list[tuple[float, LatLon, float]]:
    out = []
    for mile in geo.sample_miles(route.distance_mi, interval_mi):
        pt, _, _ = geo.interpolate_along(route.points, route.cum_mi, mile)
        drive_s = geo.value_at(route.cum_mi, route.cum_s, mile)
        out.append((mile, pt, hos.wall_clock(drive_s, with_hos)))
    return out


def _weather_points(
    grid: list[LatLon], checkpoints_per_route: list[list[tuple[float, LatLon, float]]]
) -> tuple[list[LatLon], list[int], list[list[int]], float]:
    """Distinct forecast locations, and which one each grid cell and checkpoint reads."""
    for snap in SNAP_STEPS:
        index: dict[LatLon, int] = {}
        points: list[LatLon] = []

        def slot(p: LatLon) -> int:
            if p not in index:
                index[p] = len(points)
                points.append(p)
            return index[p]

        grid_slots = [slot((round(lat, 4), round(lon, 4))) for lat, lon in grid]
        cp_slots = [[slot(round_point(pt, snap)) for _, pt, _ in cps] for cps in checkpoints_per_route]
        if len(points) <= MAX_WEATHER_POINTS:
            break
    return points, grid_slots, cp_slots, snap


def _evaluate(i: int, mile: float, pt: LatLon, sec: float, series: Series, dep_ts: float, load_lb: float) -> dict:
    t = dep_ts + sec
    s = series.at(t)
    a = risk.assess(s.wind_mph, s.rain_in_hr, s.snow_in_hr, load_lb)
    return {
        "index": i,
        "mile": round(mile, 1),
        "lat": round(pt[0], 5),
        "lon": round(pt[1], 5),
        "eta": _iso(datetime.fromtimestamp(round(t), timezone.utc)),
        "offset_s": round(sec),
        "wind_mph": round(s.wind_mph, 1),
        "gust_mph": round(s.gust_mph, 1),
        "rain_in_hr": round(s.rain_in_hr, 3),
        "snow_in_hr": round(s.snow_in_hr, 2),
        "risk": int(a.level),
        "risk_label": a.level.label,
        "wind_risk": int(a.wind),
        "rain_risk": int(a.rain),
        "snow_risk": int(a.snow),
        "score": a.score,
        "reasons": list(a.reasons),
    }


def _stretches(checkpoints: list[dict], total_mi: float) -> list[dict]:
    """Each checkpoint covers the road halfway to its neighbours; merge equal neighbours."""
    out: list[dict] = []
    n = len(checkpoints)
    for i, cp in enumerate(checkpoints):
        lo = 0.0 if i == 0 else (checkpoints[i - 1]["mile"] + cp["mile"]) / 2
        hi = total_mi if i == n - 1 else (cp["mile"] + checkpoints[i + 1]["mile"]) / 2
        if hi <= lo:
            continue
        if out and out[-1]["risk"] == cp["risk"]:
            out[-1]["end_mi"] = hi
        else:
            out.append({"start_mi": lo, "end_mi": hi, "risk": cp["risk"]})
    for s in out:
        s["start_mi"] = round(s["start_mi"], 2)
        s["end_mi"] = round(s["end_mi"], 2)
    return out


def _metrics(stretches: list[dict], route: routing.Route, departure: datetime, with_hos: bool) -> dict:
    miles = [0.0] * 5
    for s in stretches:
        miles[s["risk"]] += s["end_mi"] - s["start_mi"]
    total = sum(miles) or 1.0
    avg = sum(level * m for level, m in enumerate(miles)) / total
    worst = max((s["risk"] for s in stretches), default=0)
    elapsed = hos.wall_clock(route.duration_s, with_hos)
    return {
        "distance_mi": round(route.distance_mi, 1),
        "duration_s": round(elapsed),  # door to door, including breaks and rests
        "driving_s": round(route.duration_s),
        "stops_s": round(elapsed - route.duration_s),
        "arrival": _iso(departure + timedelta(seconds=round(elapsed))),
        "low_mi": round(miles[0], 1),
        "moderate_mi": round(miles[1], 1),
        "high_mi": round(miles[2], 1),
        "severe_mi": round(miles[3], 1),
        "no_travel_mi": round(miles[4], 1),
        "avg_risk": round(avg, 3),
        "max_risk": worst,
        "max_risk_label": risk.Risk(worst).label,
    }


def _geometry(route: routing.Route, stops: list[hos.Stop], with_hos: bool) -> list[list[float]]:
    """[lat, lon, mile, wall-clock seconds] for drawing and for moving the truck.

    Each stop appears twice (arrival and departure at the same spot), so the
    truck on the map waits there instead of crawling through the rest.
    """
    out: list[list[float]] = []
    pending = list(stops)
    for i in geo.simplify_indices(route.points, DRAW_TOLERANCE_DEG):
        while pending and pending[0].drive_s < route.cum_s[i]:
            st = pending.pop(0)
            (lat, lon), _, _ = geo.interpolate_along(route.points, route.cum_s, st.drive_s)
            mile = geo.value_at(route.cum_s, route.cum_mi, st.drive_s)
            for t in (st.start_s, st.end_s):
                out.append([round(lat, 5), round(lon, 5), round(mile, 2), round(t)])
        lat, lon = route.points[i]
        out.append([round(lat, 5), round(lon, 5), round(route.cum_mi[i], 2), round(hos.wall_clock(route.cum_s[i], with_hos))])
    return out


def _stop_dict(route: routing.Route, st: hos.Stop, departure: datetime) -> dict:
    (lat, lon), _, _ = geo.interpolate_along(route.points, route.cum_s, st.drive_s)
    return {
        "kind": st.kind,
        "label": st.label,
        "mile": round(geo.value_at(route.cum_s, route.cum_mi, st.drive_s), 1),
        "lat": round(lat, 5),
        "lon": round(lon, 5),
        "start": _iso(departure + timedelta(seconds=round(st.start_s))),
        "end": _iso(departure + timedelta(seconds=round(st.end_s))),
    }


# --------------------------------------------------------------- recommendation

CRITERIA = (
    ("no_travel_mi", "No Travel miles"),
    ("severe_mi", "Severe miles"),
    ("high_mi", "High miles"),
    ("avg_risk", "average risk"),
    ("duration_s", "travel time"),
)


def rank_key(metrics: dict) -> tuple:
    return (
        round(metrics["no_travel_mi"], 1),
        round(metrics["severe_mi"], 1),
        round(metrics["high_mi"], 1),
        round(metrics["avg_risk"], 2),
        round(metrics["duration_s"]),
    )


def recommend(results: list[dict]) -> dict:
    ordered = sorted(results, key=lambda r: rank_key(r["metrics"]))
    best = ordered[0]
    bm = best["metrics"]

    reasons = []
    for other in ordered[1:]:
        reasons.append(_compare(best["name"], bm, other["name"], other["metrics"]))

    warning = None
    if bm["no_travel_mi"] > 0:
        warning = (
            f"Every route meets No Travel conditions at this departure time "
            f"({bm['no_travel_mi']:.0f} mi even on {best['name']}). Delay the trip or choose another departure time."
        )
    elif bm["severe_mi"] > 0:
        warning = f"{best['name']} is the safest option but still has {bm['severe_mi']:.0f} Severe miles."

    return {
        "route_id": best["id"],
        "order": [r["id"] for r in ordered],
        "rule": RANK_RULE,
        "reasons": reasons,
        "warning": warning,
    }


def _compare(best_name: str, a: dict, other_name: str, b: dict) -> str:
    ka, kb = rank_key(a), rank_key(b)
    tied = []  # criteria that tie at a non-zero value are worth mentioning
    for (field, label), va, vb in zip(CRITERIA, ka, kb):
        if va == vb:
            if va:
                tied.append(label)
            continue
        if field == "avg_risk":
            detail = f"lower average risk ({va:.2f} vs {vb:.2f})"
        elif field == "duration_s":
            detail = f"faster ({_fmt_duration(va)} vs {_fmt_duration(vb)})"
        else:
            detail = f"fewer {label} ({va:.0f} vs {vb:.0f} mi)"
        prefix = f"Same {_join(tied)} as {other_name}, but " if tied else f"Versus {other_name}: "
        return prefix + detail + "."
    return f"{best_name} and {other_name} tie on every criterion; {best_name} is listed first."


def _join(items: list[str]) -> str:
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " and " + items[-1]


def _fmt_duration(seconds: float) -> str:
    minutes = int(round(seconds / 60))
    return f"{minutes // 60} h {minutes % 60:02d} m"


# ---------------------------------------------------------------------- heatmap


def corridor_grid(routes: list[routing.Route], buffer_mi: float = CORRIDOR_MI) -> tuple[list[LatLon], float]:
    samples: list[LatLon] = []
    for r in routes:
        mile = 0.0
        while mile <= r.distance_mi:
            samples.append(geo.interpolate_along(r.points, r.cum_mi, mile)[0])
            mile += 5.0
        samples.append(r.points[-1])

    cells: set[tuple[int, int]] = set()
    step = GRID_STEPS[0]
    for step in GRID_STEPS:
        reach = max(buffer_mi, step * 69.0 * 0.75)  # keep the band at least about one cell wide
        cells = _cells_near(samples, step, reach)
        if len(cells) <= MAX_GRID_CELLS:
            break
    grid = sorted((round(i * step, 4), round(j * step, 4)) for i, j in cells)
    return grid, step


def _cells_near(samples: list[LatLon], step: float, reach_mi: float) -> set[tuple[int, int]]:
    cells: set[tuple[int, int]] = set()
    dlat = reach_mi / 69.0
    for lat, lon in samples:
        dlon = reach_mi / (69.0 * max(math.cos(math.radians(lat)), 0.2))
        for i in range(math.floor((lat - dlat) / step), math.ceil((lat + dlat) / step) + 1):
            for j in range(math.floor((lon - dlon) / step), math.ceil((lon + dlon) / step) + 1):
                if (i, j) in cells:
                    continue
                if geo.haversine_mi((i * step, j * step), (lat, lon)) <= reach_mi:
                    cells.add((i, j))
    return cells


def _heatmap(
    grid: list[LatLon], slots: list[int], series: list[Series], dep_ts: float, load_lb: float, cell_deg: float, departure: datetime
) -> dict:
    values = []
    for h in range(HEATMAP_HOURS + 1):
        t = dep_ts + h * 3600
        row = []
        for s in slots:
            sample = series[s].at(t)
            row.append(round(risk.assess(sample.wind_mph, sample.rain_in_hr, sample.snow_in_hr, load_lb).score, 2))
        values.append(row)
    return {
        "start": _iso(departure),
        "hours": HEATMAP_HOURS,
        "cell_deg": cell_deg,
        "corridor_mi": CORRIDOR_MI,
        "points": [[lat, lon] for lat, lon in grid],
        "values": values,
    }


# ------------------------------------------------------------------------ utils


def _iso(t: datetime) -> str:
    return t.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")

"""Small, dependency-free geometry helpers.

Coordinates are (lat, lon) tuples in degrees everywhere in this module.
Distances are in miles unless the name says otherwise.
"""

from __future__ import annotations

import bisect
import math
from collections.abc import Sequence

EARTH_RADIUS_MI = 3958.7613
METERS_PER_MILE = 1609.344

LatLon = tuple[float, float]


def haversine_mi(a: LatLon, b: LatLon) -> float:
    lat1, lon1 = map(math.radians, a)
    lat2, lon2 = map(math.radians, b)
    dlat = lat2 - lat1
    dlon = lon2 - lon1
    h = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    return 2 * EARTH_RADIUS_MI * math.asin(math.sqrt(min(1.0, h)))


def cumulative(values: Sequence[float]) -> list[float]:
    """[a, b, c] -> [0, a, a+b, a+b+c]."""
    out = [0.0]
    total = 0.0
    for v in values:
        total += v
        out.append(total)
    return out


def interpolate_along(points: Sequence[LatLon], cum: Sequence[float], target: float) -> tuple[LatLon, int, float]:
    """Point at `target` along a polyline whose cumulative measure is `cum`.

    Returns (point, segment_index, fraction_within_segment). `cum` may be any
    monotonic measure (miles, seconds); the caller decides.
    """
    if target <= cum[0]:
        return points[0], 0, 0.0
    if target >= cum[-1]:
        return points[-1], len(points) - 2, 1.0
    i = bisect.bisect_right(cum, target) - 1
    seg_len = cum[i + 1] - cum[i]
    f = 0.0 if seg_len <= 0 else (target - cum[i]) / seg_len
    a, b = points[i], points[i + 1]
    return (a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f), i, f


def value_at(cum_x: Sequence[float], ys: Sequence[float], x: float) -> float:
    """Linear interpolation of ys over the monotonic x axis cum_x."""
    if x <= cum_x[0]:
        return ys[0]
    if x >= cum_x[-1]:
        return ys[-1]
    i = bisect.bisect_right(cum_x, x) - 1
    span = cum_x[i + 1] - cum_x[i]
    f = 0.0 if span <= 0 else (x - cum_x[i]) / span
    return ys[i] + (ys[i + 1] - ys[i]) * f


def sample_miles(total_mi: float, interval_mi: float) -> list[float]:
    """Checkpoint positions: start, every `interval_mi`, and the destination."""
    if interval_mi <= 0:
        raise ValueError("interval must be positive")
    marks = [0.0]
    m = interval_mi
    while m < total_mi - 1e-6:
        marks.append(m)
        m += interval_mi
    if total_mi > 0:
        marks.append(total_mi)
    return marks


def simplify_indices(points: Sequence[LatLon], tolerance_deg: float = 0.0008) -> list[int]:
    """Indices kept by Ramer-Douglas-Peucker in plain lat/lon space (fine for drawing)."""
    n = len(points)
    if n < 3:
        return list(range(n))
    keep = [False] * n
    keep[0] = keep[-1] = True
    stack = [(0, n - 1)]
    tol2 = tolerance_deg * tolerance_deg
    while stack:
        s, e = stack.pop()
        ax, ay = points[s]
        bx, by = points[e]
        dx, dy = bx - ax, by - ay
        seg2 = dx * dx + dy * dy
        best, best_i = -1.0, -1
        for i in range(s + 1, e):
            px, py = points[i]
            if seg2 == 0:
                d2 = (px - ax) ** 2 + (py - ay) ** 2
            else:
                t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / seg2))
                qx, qy = ax + t * dx, ay + t * dy
                d2 = (px - qx) ** 2 + (py - qy) ** 2
            if d2 > best:
                best, best_i = d2, i
        if best > tol2 and best_i > 0:
            keep[best_i] = True
            stack.append((s, best_i))
            stack.append((best_i, e))
    return [i for i, k in enumerate(keep) if k]


def simplify(points: Sequence[LatLon], tolerance_deg: float = 0.0008) -> list[LatLon]:
    return [points[i] for i in simplify_indices(points, tolerance_deg)]


def offset_point(origin: LatLon, destination: LatLon, anchor: LatLon, fraction: float) -> LatLon:
    """Point displaced sideways from `anchor`, perpendicular to origin->destination.

    `fraction` is a share of the straight-line trip length; the sign picks the side.
    Used to coax the router into a genuinely different third route.
    """
    lat0 = math.radians((origin[0] + destination[0]) / 2)
    # Work in a local equirectangular frame so "perpendicular" is meaningful.
    dx = (destination[1] - origin[1]) * math.cos(lat0)
    dy = destination[0] - origin[0]
    length = math.hypot(dx, dy) or 1e-9
    px, py = -dy / length, dx / length
    shift = fraction * length
    return (anchor[0] + py * shift, anchor[1] + px * shift / max(math.cos(lat0), 1e-6))


def overlap_fraction(candidate: Sequence[LatLon], existing: Sequence[LatLon], radius_mi: float = 0.6) -> float:
    """Share of the candidate's length that runs within `radius_mi` of `existing`."""
    if len(candidate) < 2 or len(existing) < 2:
        return 0.0
    cell = 0.02  # degrees, ~1.4 mi; neighbours are checked so radius <= cell works
    grid: dict[tuple[int, int], list[LatLon]] = {}
    for p in _densify(existing, 0.3):
        grid.setdefault((int(p[0] // cell), int(p[1] // cell)), []).append(p)

    covered = 0.0
    total = 0.0
    dense = _densify(candidate, 0.5)
    for a, b in zip(dense, dense[1:]):
        seg = haversine_mi(a, b)
        total += seg
        gx, gy = int(a[0] // cell), int(a[1] // cell)
        near = False
        for ix in (gx - 1, gx, gx + 1):
            for iy in (gy - 1, gy, gy + 1):
                for q in grid.get((ix, iy), ()):
                    if haversine_mi(a, q) <= radius_mi:
                        near = True
                        break
                if near:
                    break
            if near:
                break
        if near:
            covered += seg
    return covered / total if total else 0.0


def _densify(points: Sequence[LatLon], step_mi: float) -> list[LatLon]:
    out: list[LatLon] = [points[0]]
    for a, b in zip(points, points[1:]):
        d = haversine_mi(a, b)
        n = int(d // step_mi)
        for k in range(1, n + 1):
            f = k * step_mi / d
            out.append((a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f))
        out.append(b)
    return out

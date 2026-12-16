"""Hourly forecasts for many points at once.

Live provider: Open-Meteo (https://open-meteo.com), no key needed. One request
carries up to WEATHER_BATCH_SIZE locations, batches run in parallel, and each
location's series is cached for 30 minutes so re-planning the same trip with a
different load or sampling interval costs no extra calls.

Units come back already converted by the API: wind in mph, rain and snowfall in
inches. Open-Meteo's hourly precipitation values are totals for the hour that
ENDS at the timestamp, which is the same number as an in/hr rate for that hour.

Rain for the risk rules is `rain + showers` (large-scale plus convective rain).
Snow is `snowfall` (fresh snow depth). Wind is the sustained 10 m wind; gusts
are returned for display but the brief's thresholds are applied to sustained
wind. Missing values (null) are counted and reported, and treated as zero.
"""

from __future__ import annotations

import math
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Protocol

from django.conf import settings
from django.core.cache import cache

from .geo import LatLon, haversine_mi
from .http import UpstreamError, get_json

OPEN_METEO_URL = "https://api.open-meteo.com/v1/forecast"
HOURLY = ("wind_speed_10m", "wind_gusts_10m", "rain", "showers", "snowfall")
CACHE_SECONDS = 30 * 60


@dataclass(frozen=True)
class Sample:
    wind_mph: float
    gust_mph: float
    rain_in_hr: float
    snow_in_hr: float


@dataclass
class Series:
    """Hourly values starting at `start` (unix seconds, on the hour, UTC)."""

    start: float
    wind: list[float]
    gust: list[float]
    rain: list[float]
    snow: list[float]
    missing: int = 0  # null values the API returned for this location

    def at(self, t: float) -> Sample:
        """Conditions at unix time `t`.

        Sustained wind is an instant value, so it is interpolated between the
        surrounding hours. Rain, snow and gusts are totals or maxima over the
        PRECEDING hour, so they use the value for the hour the moment falls in
        (stamped at the END of that hour): 14:20 reads the 14:00-15:00 value.
        """
        n = len(self.wind)
        x = (t - self.start) / 3600.0
        if x <= 0:
            i0 = i1 = 0
            f = 0.0
        elif x >= n - 1:
            i0 = i1 = n - 1
            f = 0.0
        else:
            i0 = int(x)
            i1 = i0 + 1
            f = x - i0
        bucket = min(max(math.floor(x) + 1, 0), n - 1)
        return Sample(
            wind_mph=self.wind[i0] + (self.wind[i1] - self.wind[i0]) * f,
            gust_mph=self.gust[bucket],
            rain_in_hr=self.rain[bucket],
            snow_in_hr=self.snow[bucket],
        )


class WeatherProvider(Protocol):
    name: str

    def fetch(self, points: list[LatLon], start: datetime, end: datetime) -> list[Series]: ...


def get_provider() -> WeatherProvider:
    return DemoWeather() if settings.WEATHER_PROVIDER == "demo" else OpenMeteo()


def round_point(p: LatLon, step: float = 0.05) -> LatLon:
    """Snap to a lattice. 0.05 deg (about 3.5 mi) is close to the 3 km HRRR grid
    Open-Meteo uses over the US, so nearby checkpoints share one forecast call."""
    return (round(round(p[0] / step) * step, 4), round(round(p[1] / step) * step, 4))


# --------------------------------------------------------------------- Open-Meteo


class OpenMeteo:
    name = "open-meteo"

    def fetch(self, points: list[LatLon], start: datetime, end: datetime) -> list[Series]:
        start_s, end_s = _fmt(start), _fmt(end)
        keys = [f"wx:{lat:.2f},{lon:.2f}:{start_s}:{end_s}" for lat, lon in points]
        found = cache.get_many(keys)
        missing = [i for i, k in enumerate(keys) if k not in found]

        size = settings.WEATHER_BATCH_SIZE
        batches = [missing[i : i + size] for i in range(0, len(missing), size)]
        if batches:
            error: UpstreamError | None = None
            with ThreadPoolExecutor(max_workers=min(4, len(batches))) as pool:
                futures = {
                    pool.submit(self._fetch_batch, [points[i] for i in b], start_s, end_s): b for b in batches
                }
                for future in as_completed(futures):
                    try:
                        series_list = future.result()
                    except UpstreamError as exc:
                        error = exc
                        continue
                    # Cache each batch as soon as it arrives, so a retry only refetches what failed.
                    fresh = {keys[i]: s for i, s in zip(futures[future], series_list)}
                    cache.set_many(fresh, CACHE_SECONDS)
                    found.update(fresh)
            if error:
                raise error
        return [found[k] for k in keys]

    def _fetch_batch(self, points: list[LatLon], start_s: str, end_s: str) -> list[Series]:
        params = {
            "latitude": ",".join(f"{lat:.2f}" for lat, _ in points),
            "longitude": ",".join(f"{lon:.2f}" for _, lon in points),
            "hourly": ",".join(HOURLY),
            "wind_speed_unit": "mph",
            "precipitation_unit": "inch",
            "timezone": "UTC",
            "start_hour": start_s,
            "end_hour": end_s,
        }
        data = get_json("Open-Meteo forecast", OPEN_METEO_URL, params, timeout=25)
        items = data if isinstance(data, list) else [data]
        if len(items) != len(points):
            raise UpstreamError("Open-Meteo forecast", "Open-Meteo returned the wrong number of locations.")
        return [parse_open_meteo(item) for item in items]


def parse_open_meteo(item: dict) -> Series:
    try:
        hourly = item["hourly"]
        times = hourly["time"]
        first = datetime.fromisoformat(times[0]).replace(tzinfo=timezone.utc).timestamp()
    except (KeyError, IndexError, TypeError, ValueError) as exc:
        raise UpstreamError("Open-Meteo forecast", "Open-Meteo returned an unexpected format.") from exc

    missing = 0

    def col(name: str, required: bool = True) -> list[float]:
        nonlocal missing
        values = hourly.get(name) or [None] * len(times)
        nulls = sum(v is None for v in values)
        if required:
            missing += nulls
        return [float(v) if v is not None else 0.0 for v in values]

    # Round the sum: 0.01 + 0.09 must be 0.10 (Moderate), not 0.0999... (Low).
    # Showers is optional: some models never report it.
    rain = [round(a + b, 4) for a, b in zip(col("rain"), col("showers", required=False))]
    return Series(
        start=first,
        wind=col("wind_speed_10m"),
        gust=col("wind_gusts_10m", required=False),
        rain=rain,
        snow=col("snowfall"),
        missing=missing,
    )


def _fmt(t: datetime) -> str:
    return t.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M")


# --------------------------------------------------------------------------- demo


class DemoWeather:
    """Deterministic made-up weather: a storm that drifts north-east across the
    southern Plains. Used for offline development, tests and demos when the
    forecast API is unreachable. Never presented as a real forecast.
    """

    name = "demo"

    def fetch(self, points: list[LatLon], start: datetime, end: datetime) -> list[Series]:
        hours = int((end - start).total_seconds() // 3600) + 1
        return [self._series(p, start.timestamp(), hours) for p in points]

    @staticmethod
    def _series(p: LatLon, start: float, hours: int) -> Series:
        wind, gust, rain, snow = [], [], [], []
        for h in range(hours):
            centre = (33.2 + 0.11 * h, -103.8 + 0.17 * h)
            d = haversine_mi(p, centre)
            core = math.exp(-((d / 160) ** 2))
            ripple = math.sin(p[0] * 1.7 + p[1] * 0.9 + h * 0.25) ** 2
            w = 9 + 7 * ripple + 46 * core
            band = math.exp(-(((d - 70) / 75) ** 2))
            precip = 0.85 * band * (0.7 + 0.3 * ripple)
            cold = p[0] > 36.8
            wind.append(round(w, 1))
            gust.append(round(w * 1.35, 1))
            rain.append(0.0 if cold else round(precip, 3))
            snow.append(round(precip * 3.0, 2) if cold else 0.0)
        return Series(start=start, wind=wind, gust=gust, rain=rain, snow=snow)

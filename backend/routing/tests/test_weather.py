from datetime import datetime, timezone
from unittest import mock

from django.core.cache import cache
from django.test import SimpleTestCase, override_settings

from routing.services import weather
from routing.services.risk import Risk, classify_rain
from routing.services.weather import OpenMeteo, Series, parse_open_meteo

T0 = datetime(2026, 12, 17, 6, tzinfo=timezone.utc)


def open_meteo_item(lat, lon, hours=4, wind=10.0):
    """Shape of one location in an Open-Meteo multi-location response."""
    return {
        "latitude": lat,
        "longitude": lon,
        "hourly_units": {"wind_speed_10m": "mp/h", "rain": "inch", "snowfall": "inch"},
        "hourly": {
            "time": [f"2026-12-17T{6 + h:02d}:00" for h in range(hours)],
            "wind_speed_10m": [wind + h for h in range(hours)],
            "wind_gusts_10m": [wind * 1.5] * hours,
            "rain": [0.1] * hours,
            "showers": [0.05] + [None] * (hours - 1),
            "snowfall": [0.0] * hours,
        },
    }


class SeriesTests(SimpleTestCase):
    def setUp(self):
        self.s = Series(start=T0.timestamp(), wind=[10, 20, 30], gust=[0, 0, 0], rain=[0.0, 0.2, 0.4], snow=[0, 0, 0])

    def test_wind_is_interpolated(self):
        self.assertAlmostEqual(self.s.at(T0.timestamp() + 1800).wind_mph, 15)

    def test_rain_uses_the_hour_the_moment_falls_in(self):
        # 06:30 lies in 06:00-07:00, whose total is stamped 07:00.
        self.assertEqual(self.s.at(T0.timestamp() + 1800).rain_in_hr, 0.2)
        # Exactly 07:00 starts the next hour (07:00-08:00).
        self.assertEqual(self.s.at(T0.timestamp() + 3600).rain_in_hr, 0.4)

    def test_clamps_outside_the_window(self):
        self.assertEqual(self.s.at(T0.timestamp() - 7200).wind_mph, 10)
        self.assertEqual(self.s.at(T0.timestamp() + 99 * 3600).wind_mph, 30)


class ParseTests(SimpleTestCase):
    def test_rain_adds_showers_and_nulls_become_zero(self):
        s = parse_open_meteo(open_meteo_item(35, -100))
        self.assertEqual(s.start, T0.timestamp())
        self.assertAlmostEqual(s.rain[0], 0.15)
        self.assertAlmostEqual(s.rain[1], 0.1)
        self.assertEqual(s.wind[:2], [10.0, 11.0])
        self.assertEqual(s.missing, 0)  # showers is optional, so its nulls are not "missing"

    def test_rain_sum_does_not_slip_under_a_threshold(self):
        item = open_meteo_item(35, -100)
        item["hourly"]["rain"][0] = 0.01
        item["hourly"]["showers"][0] = 0.09
        s = parse_open_meteo(item)
        self.assertEqual(classify_rain(s.rain[0]), Risk.MODERATE)

    def test_missing_required_values_are_counted(self):
        item = open_meteo_item(35, -100)
        item["hourly"]["wind_speed_10m"][2] = None
        self.assertEqual(parse_open_meteo(item).missing, 1)


@override_settings(WEATHER_BATCH_SIZE=2)
class OpenMeteoFetchTests(SimpleTestCase):
    def setUp(self):
        cache.clear()

    def test_batches_requests_and_caches_results(self):
        points = [(35.0, -100.0), (35.5, -100.5), (36.0, -101.0)]
        calls = []

        def fake_get_json(service, url, params, timeout):
            calls.append(params)
            lats = params["latitude"].split(",")
            lons = params["longitude"].split(",")
            items = [open_meteo_item(float(a), float(b)) for a, b in zip(lats, lons)]
            return items if len(items) > 1 else items[0]  # one location comes back as an object

        end = datetime(2026, 12, 17, 9, tzinfo=timezone.utc)
        with mock.patch.object(weather, "get_json", side_effect=fake_get_json):
            first = OpenMeteo().fetch(points, T0, end)
            again = OpenMeteo().fetch(points, T0, end)

        self.assertEqual(len(calls), 2)  # 2 + 1 locations, nothing on the second call
        self.assertEqual(calls[0]["wind_speed_unit"], "mph")
        self.assertEqual(calls[0]["precipitation_unit"], "inch")
        self.assertEqual(calls[0]["start_hour"], "2026-12-17T06:00")
        self.assertEqual(calls[0]["end_hour"], "2026-12-17T09:00")
        self.assertEqual(len(first), 3)
        self.assertEqual([s.wind for s in first], [s.wind for s in again])

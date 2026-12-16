from datetime import datetime, timezone
from unittest import mock

from django.core.cache import cache
from django.test import SimpleTestCase, override_settings

from routing.services import geo
from routing.services.geocoding import Place
from routing.services.planner import HEATMAP_HOURS, TripRequest, plan_trip, recommend
from routing.services.weather import Series

DALLAS = Place("Dallas, Texas, USA", 32.7767, -96.7970)
DENVER = Place("Denver, Colorado, USA", 39.7392, -104.9903)
DEPARTURE = datetime(2026, 12, 17, 12, 0, tzinfo=timezone.utc)


class FakeWeather:
    """Weather from a function of (lat, lon, hours after window start)."""

    name = "fake"

    def __init__(self, fn):
        self.fn = fn

    def fetch(self, points, start, end):
        hours = int((end - start).total_seconds() // 3600) + 1
        out = []
        for lat, lon in points:
            rows = [self.fn(lat, lon, h) for h in range(hours)]
            out.append(
                Series(
                    start=start.timestamp(),
                    wind=[r[0] for r in rows],
                    gust=[r[0] * 1.3 for r in rows],
                    rain=[r[1] for r in rows],
                    snow=[r[2] for r in rows],
                )
            )
        return out


def calm(lat, lon, h):
    return (5.0, 0.0, 0.0)


def trip(load=20_000, interval=25):
    return TripRequest(DALLAS, DENVER, DEPARTURE, load, interval)


@override_settings(ROUTING_PROVIDER="fixture", TRUCK_MAX_SPEED_MPH=65)
class PlanTests(SimpleTestCase):
    def setUp(self):
        cache.clear()

    def test_checkpoints_cover_the_route_with_increasing_etas(self):
        out = plan_trip(trip(interval=25), FakeWeather(calm))
        for route in out["routes"]:
            cps = route["checkpoints"]
            distance = route["metrics"]["distance_mi"]
            self.assertEqual(len(cps), len(geo.sample_miles(distance, 25)))
            self.assertEqual(cps[0]["mile"], 0)
            self.assertAlmostEqual(cps[-1]["mile"], distance, delta=0.1)
            self.assertEqual(cps[0]["eta"], "2026-12-17T12:00:00Z")
            etas = [c["offset_s"] for c in cps]
            self.assertEqual(etas, sorted(etas))

    def test_risk_miles_add_up_to_route_length(self):
        out = plan_trip(trip(), FakeWeather(lambda lat, lon, h: (30.0 if lat > 36 else 10.0, 0.0, 0.0)))
        for route in out["routes"]:
            m = route["metrics"]
            total = m["low_mi"] + m["moderate_mi"] + m["high_mi"] + m["severe_mi"] + m["no_travel_mi"]
            self.assertAlmostEqual(total, m["distance_mi"], delta=0.5)
            self.assertGreater(m["moderate_mi"], 0)

    def test_weather_is_read_at_the_trucks_eta_not_at_departure(self):
        # Hurricane-force wind for the first two hours, calm afterwards.
        out = plan_trip(trip(), FakeWeather(lambda lat, lon, h: (60.0 if h < 2 else 5.0, 0.0, 0.0)))
        cps = out["routes"][0]["checkpoints"]
        self.assertEqual(cps[0]["risk_label"], "No Travel")
        self.assertEqual(cps[-1]["risk_label"], "Low")

    def test_calm_weather_picks_the_fastest_route(self):
        out = plan_trip(trip(), FakeWeather(calm))
        fastest = min(out["routes"], key=lambda r: r["metrics"]["duration_s"])
        self.assertEqual(out["recommendation"]["route_id"], fastest["id"])
        self.assertIn("faster", out["recommendation"]["reasons"][0])
        self.assertIsNone(out["recommendation"]["warning"])

    def test_heavy_load_turns_strong_wind_into_no_travel_and_warns(self):
        windy = FakeWeather(lambda lat, lon, h: (48.0, 0.0, 0.0))
        light = plan_trip(trip(load=20_000), windy)
        heavy = plan_trip(trip(load=35_000), windy)
        self.assertEqual(light["routes"][0]["metrics"]["max_risk_label"], "Severe")
        self.assertEqual(heavy["routes"][0]["metrics"]["max_risk_label"], "No Travel")
        self.assertIn("Every route", heavy["recommendation"]["warning"])

    def test_storm_on_the_fastest_route_moves_the_recommendation(self):
        fastest_id = plan_trip(trip(), FakeWeather(calm))["routes"][0]["id"]
        fastest = plan_trip(trip(), FakeWeather(calm))["routes"][0]
        # Put a snow storm on the middle of the fastest route only.
        mid = fastest["checkpoints"][len(fastest["checkpoints"]) // 2]

        def storm(lat, lon, h):
            near = geo.haversine_mi((lat, lon), (mid["lat"], mid["lon"])) < 30
            return (10.0, 0.0, 2.5 if near else 0.0)

        out = plan_trip(trip(), FakeWeather(storm))
        by_id = {r["id"]: r for r in out["routes"]}
        self.assertGreater(by_id[fastest_id]["metrics"]["severe_mi"], 0)
        self.assertNotEqual(out["recommendation"]["route_id"], fastest_id)

    def test_heatmap_has_49_hourly_frames_and_includes_checkpoints(self):
        out = plan_trip(trip(), FakeWeather(calm))
        heat = out["heatmap"]
        self.assertEqual(len(heat["values"]), HEATMAP_HOURS + 1)
        self.assertTrue(all(len(row) == len(heat["points"]) for row in heat["values"]))
        heat_points = {tuple(p) for p in heat["points"]}
        for route in out["routes"]:
            for c in route["checkpoints"]:
                self.assertIn((c["lat"], c["lon"]), heat_points)

    def test_driver_breaks_delay_later_checkpoints(self):
        with_hos = plan_trip(trip(), FakeWeather(calm))
        no_hos = plan_trip(TripRequest(DALLAS, DENVER, DEPARTURE, 20_000, 25, hos=False), FakeWeather(calm))
        a, b = with_hos["routes"][0], no_hos["routes"][0]
        # Every Dallas-Denver route needs more than 11 h of driving: one 30 min break and one 10 h rest.
        self.assertEqual([s["kind"] for s in a["stops"]], ["break", "rest"])
        self.assertEqual(a["metrics"]["stops_s"], 10.5 * 3600)
        self.assertEqual(a["metrics"]["duration_s"], b["metrics"]["duration_s"] + 10.5 * 3600)
        self.assertEqual(b["stops"], [])
        self.assertEqual(a["checkpoints"][-1]["offset_s"], a["metrics"]["duration_s"])
        # Before the first break the two plans agree.
        self.assertEqual(a["checkpoints"][3]["offset_s"], b["checkpoints"][3]["offset_s"])

    def test_truck_waits_at_stops_on_the_map(self):
        route = plan_trip(trip(), FakeWeather(calm))["routes"][0]
        times = [p[3] for p in route["geometry"]]
        self.assertEqual(times, sorted(times))
        rest = next(s for s in route["stops"] if s["kind"] == "rest")
        waits = [
            (p, q) for p, q in zip(route["geometry"], route["geometry"][1:]) if p[:3] == q[:3] and q[3] - p[3] == 36_000
        ]
        self.assertEqual(len(waits), 1)
        self.assertAlmostEqual(waits[0][0][2], rest["mile"], delta=0.1)

    def test_long_trips_snap_forecasts_more_coarsely(self):
        with mock.patch("routing.services.planner.MAX_WEATHER_POINTS", 150):
            out = plan_trip(trip(interval=10), FakeWeather(calm))
        self.assertIn("deg grid", " ".join(out["meta"]["notes"]))
        self.assertLessEqual(out["meta"]["weather_points"], 150 + 160)


def result(rid, **m):
    base = {"no_travel_mi": 0, "severe_mi": 0, "high_mi": 0, "avg_risk": 0.0, "duration_s": 36_000}
    base.update(m)
    return {"id": rid, "name": f"Route {rid}", "metrics": base}


class RecommendTests(SimpleTestCase):
    def test_fewest_severe_miles_beats_speed(self):
        rec = recommend([result("A", severe_mi=40, duration_s=30_000), result("B", duration_s=40_000)])
        self.assertEqual(rec["route_id"], "B")
        self.assertIn("fewer Severe miles (0 vs 40 mi)", rec["reasons"][0])

    def test_high_miles_break_a_severe_tie(self):
        rec = recommend([result("A", severe_mi=10, high_mi=50), result("B", severe_mi=10, high_mi=20)])
        self.assertEqual(rec["route_id"], "B")
        self.assertIn("Same Severe miles", rec["reasons"][0])

    def test_average_risk_then_time(self):
        rec = recommend([result("A", avg_risk=0.5), result("B", avg_risk=0.2), result("C", avg_risk=0.2, duration_s=30_000)])
        self.assertEqual(rec["order"], ["C", "B", "A"])

    def test_no_travel_ranks_below_everything(self):
        rec = recommend([result("A", no_travel_mi=5), result("B", severe_mi=200)])
        self.assertEqual(rec["route_id"], "B")
        self.assertIn("still has 200 Severe miles", rec["warning"])

from datetime import datetime, timedelta, timezone
from unittest import mock

from django.core.cache import cache
from django.test import SimpleTestCase, override_settings
from rest_framework.test import APIClient

from routing.services.http import UpstreamError


def body(**overrides):
    departure = (datetime.now(timezone.utc) + timedelta(hours=2)).isoformat()
    data = {
        "origin": {"label": "Dallas, Texas, USA", "lat": 32.7767, "lon": -96.797},
        "destination": {"label": "Denver, Colorado, USA", "lat": 39.7392, "lon": -104.9903},
        "departure": departure,
        "load_lb": 38_000,
        "interval_mi": 25,
    }
    data.update(overrides)
    return data


@override_settings(ROUTING_PROVIDER="fixture", WEATHER_PROVIDER="demo", GEOCODER="demo")
class ApiTests(SimpleTestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()

    def test_plan_returns_three_ranked_routes(self):
        res = self.client.post("/api/plan", body(), format="json")
        self.assertEqual(res.status_code, 200, res.content)
        data = res.json()
        self.assertEqual(len(data["routes"]), 3)
        self.assertEqual(sorted(r["rank"] for r in data["routes"]), [1, 2, 3])
        self.assertEqual(sum(r["recommended"] for r in data["routes"]), 1)
        self.assertEqual(data["meta"]["weather_source"], "demo")
        self.assertTrue(data["request"]["hos"])

    def test_hos_can_be_switched_off(self):
        res = self.client.post("/api/plan", body(hos=False), format="json")
        self.assertEqual(res.status_code, 200, res.content)
        self.assertTrue(all(r["stops"] == [] for r in res.json()["routes"]))

    def test_rejects_an_unsupported_interval(self):
        res = self.client.post("/api/plan", body(interval_mi=15), format="json")
        self.assertEqual(res.status_code, 400)
        self.assertIn("interval_mi", res.json()["fields"])

    def test_rejects_a_departure_in_the_past(self):
        past = (datetime.now(timezone.utc) - timedelta(hours=3)).isoformat()
        res = self.client.post("/api/plan", body(departure=past), format="json")
        self.assertEqual(res.status_code, 400)
        self.assertIn("departure", res.json()["fields"])

    def test_rejects_a_departure_without_time_zone(self):
        res = self.client.post("/api/plan", body(departure="2026-12-20T08:00:00"), format="json")
        self.assertEqual(res.status_code, 400)

    def test_rejects_overweight_loads(self):
        res = self.client.post("/api/plan", body(load_lb=120_000), format="json")
        self.assertEqual(res.status_code, 400)

    def test_upstream_failures_become_502_with_a_message(self):
        with mock.patch("routing.views.plan_trip", side_effect=UpstreamError("OSRM router", "OSRM is down.")):
            res = self.client.post("/api/plan", body(), format="json")
        self.assertEqual(res.status_code, 502)
        self.assertEqual(res.json()["error"], "OSRM is down.")

    def test_geocode(self):
        res = self.client.get("/api/geocode", {"q": "denv"})
        self.assertEqual(res.json()["results"][0]["label"], "Denver, Colorado, USA")
        res = self.client.get("/api/geocode", {"q": "32.7, -96.8"})
        self.assertEqual(res.json()["results"][0]["lat"], 32.7)

    def test_health(self):
        self.assertEqual(self.client.get("/api/health").json()["status"], "ok")
